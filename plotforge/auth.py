"""Accounts and login sessions, stored in SQLite next to the workspace data."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field

from plotforge import storage

SESSION_COOKIE = "plotforge_session"
SESSION_DAYS = 30
MIN_PASSWORD_LENGTH = 8
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
_DB_LOCK = threading.Lock()


class AuthError(ValueError):
    """A sign-up or login problem the writer can fix (shown as-is)."""


class TooManyAttempts(AuthError):
    """Raised while a client is cooling down after repeated failures."""


class AttemptLimiter:
    """Counts failed attempts per key in a sliding window, in memory.

    Keys combine the client address with the email, so someone guessing passwords is slowed
    down without letting them lock the real owner out from elsewhere.
    """

    def __init__(self, *, max_failures: int, window_seconds: float, clock=time.monotonic) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque[float]:
        failures = self._failures.get(key)
        if failures is None:
            return deque()
        while failures and failures[0] <= now - self.window_seconds:
            failures.popleft()
        if not failures:
            del self._failures[key]
        return failures

    def check(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            failures = self._recent(key, now)
            if len(failures) >= self.max_failures:
                wait = int(failures[0] + self.window_seconds - now) + 1
                minutes = max(1, (wait + 59) // 60)
                raise TooManyAttempts(f"시도가 너무 많아요. {minutes}분 뒤에 다시 시도해 주세요.")

    def fail(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            self._recent(key, now)
            self._failures.setdefault(key, deque()).append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    display_name: str = Field(default="", max_length=40)
    invite_code: str = Field(default="", max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)


@dataclass(frozen=True)
class User:
    id: str
    email: str
    display_name: str

    def public(self) -> dict[str, str]:
        return {"id": self.id, "email": self.email, "display_name": self.display_name or self.email.split("@")[0]}


def login_required() -> bool:
    return os.environ.get("PLOTFORGE_REQUIRE_LOGIN", "").strip().lower() in {"1", "true", "yes", "on"}


def _db_path() -> Path:
    # Accounts share the database file with the saved works; without a data directory
    # (local runs) they go to a temporary file.
    return storage.database_path() or Path(tempfile.gettempdir()) / "plotforge-auth.db"


def _db():
    return storage.transaction(_db_path())


def _now() -> datetime:
    return datetime.now(UTC)


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(digest.hex(), digest_hex)


# Checked against when the email is unknown, so a login takes the same time either way.
_DUMMY_HASH = _hash_password(secrets.token_hex(8))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def signup(request: SignupRequest) -> User:
    email = _normalize_email(request.email)
    if not _EMAIL_PATTERN.match(email):
        raise AuthError("이메일 형식을 확인해 주세요.")
    if len(request.password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"비밀번호는 {MIN_PASSWORD_LENGTH}자 이상이어야 해요.")
    expected_code = os.environ.get("PLOTFORGE_SIGNUP_CODE", "").strip()
    if expected_code and not hmac.compare_digest(request.invite_code.strip().encode("utf-8"), expected_code.encode("utf-8")):
        raise AuthError("초대 코드가 맞지 않아요.")
    user = User(id=uuid.uuid4().hex, email=email, display_name=request.display_name.strip())
    password_hash = _hash_password(request.password)
    with _DB_LOCK, _db() as connection:
        if connection.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise AuthError("이미 가입된 이메일이에요. 로그인해 주세요.")
        is_first_user = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        connection.execute(
            "INSERT INTO users (id, email, display_name, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (user.id, user.email, user.display_name, password_hash, _now().isoformat()),
        )
        if is_first_user:
            # Copied before the account is committed: if the copy fails, the sign-up is rolled
            # back and can simply be retried, so the earlier manuscripts are never stranded.
            _adopt_single_user_data(connection, user.id)
    return user


def _adopt_single_user_data(connection: sqlite3.Connection, user_id: str) -> None:
    """The first account inherits what was written before login existed."""
    storage.copy_owner_data(connection, storage.SINGLE_USER, user_id)


def authenticate(request: LoginRequest) -> User:
    email = _normalize_email(request.email)
    with _DB_LOCK, _db() as connection:
        row = connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        _verify_password(request.password, _DUMMY_HASH)
        raise AuthError("이메일 또는 비밀번호가 맞지 않아요.")
    if not _verify_password(request.password, row["password_hash"]):
        raise AuthError("이메일 또는 비밀번호가 맞지 않아요.")
    return User(id=row["id"], email=row["email"], display_name=row["display_name"])


def create_session(user: User) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (_now() + timedelta(days=SESSION_DAYS)).isoformat()
    with _DB_LOCK, _db() as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at < ?", (_now().isoformat(),))
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (_token_hash(token), user.id, expires_at),
        )
    return token


def user_for_session(token: str | None) -> User | None:
    if not token:
        return None
    with _DB_LOCK, _db() as connection:
        row = connection.execute(
            """
            SELECT users.id, users.email, users.display_name, sessions.expires_at
            FROM sessions JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ?
            """,
            (_token_hash(token),),
        ).fetchone()
    if row is None or row["expires_at"] < _now().isoformat():
        return None
    return User(id=row["id"], email=row["email"], display_name=row["display_name"])


def end_session(token: str | None) -> None:
    if not token:
        return
    with _DB_LOCK, _db() as connection:
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
