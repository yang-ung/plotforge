"""Accounts and login sessions, stored in SQLite next to the workspace data."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field

from plotforge.workspaces import _legacy_workspace_path, data_dir, user_workspace_path

SESSION_COOKIE = "plotforge_session"
SESSION_DAYS = 30
MIN_PASSWORD_LENGTH = 8
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
_DB_LOCK = threading.Lock()


class AuthError(ValueError):
    """A sign-up or login problem the writer can fix (shown as-is)."""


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
    raw = os.environ.get("PLOTFORGE_AUTH_DB_PATH", "").strip()
    if raw:
        return Path(raw)
    base = data_dir()
    if base:
        return base / "plotforge.db"
    return Path(tempfile.gettempdir()) / "plotforge-auth.db"


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """One connection per call, committed and closed on the way out."""
    connection = _connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        );
        """
    )
    return connection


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
            _adopt_single_user_data(user.id)
    return user


def _adopt_single_user_data(user_id: str) -> None:
    """The first account inherits what was written before login existed."""
    legacy = _legacy_workspace_path()
    target = user_workspace_path(user_id)
    if not legacy or not target or not legacy.exists() or target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(legacy, target)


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
