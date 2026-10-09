"""Where saved data lives: one SQLite file in the data directory, with history and daily backups."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# The single-user data (login off) is stored under this owner; accounts use their user id.
SINGLE_USER = ""
# A copy of an owner's data is kept at most this often, and only the newest few are kept.
HISTORY_INTERVAL = timedelta(minutes=10)
HISTORY_KEEP = 50
BACKUP_KEEP_DAYS = 14

logger = logging.getLogger(__name__)

_SCHEMA = """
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
CREATE TABLE IF NOT EXISTS workspace_data (
    owner TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    payload TEXT NOT NULL,
    saved_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS workspace_history_owner ON workspace_history(owner, id);
"""


def legacy_workspace_path() -> Path | None:
    """The JSON file the single-user data was kept in before the database existed."""
    raw = os.environ.get("PLOTFORGE_CUSTOM_WORKSPACES_PATH", "").strip()
    if raw:
        return Path(raw)
    default = Path("/app/data/custom_workspaces.json")
    if default.parent.exists():
        return default
    return None


def data_dir() -> Path | None:
    legacy = legacy_workspace_path()
    return legacy.parent if legacy else None


def legacy_owner_file(owner: str) -> Path | None:
    """The JSON file an owner's data was kept in before the database existed."""
    if owner == SINGLE_USER:
        return legacy_workspace_path()
    base = data_dir()
    return base / "users" / owner / "custom_workspaces.json" if base else None


def database_path() -> Path | None:
    raw = os.environ.get("PLOTFORGE_DB_PATH", "").strip() or os.environ.get("PLOTFORGE_AUTH_DB_PATH", "").strip()
    if raw:
        return Path(raw)
    base = data_dir()
    return base / "plotforge.db" if base else None


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.executescript(_SCHEMA)
    return connection


@contextmanager
def transaction(path: Path) -> Iterator[sqlite3.Connection]:
    """One connection per call, committed (or rolled back) and closed on the way out."""
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _now() -> datetime:
    return datetime.now(UTC)


def load_payload(owner: str) -> dict[str, Any] | None:
    """The owner's saved data, moving it over from the old JSON file the first time."""
    path = database_path()
    if not path:
        return None
    with transaction(path) as connection:
        row = connection.execute("SELECT payload FROM workspace_data WHERE owner = ?", (owner,)).fetchone()
        if row is not None:
            return _parse(row["payload"])
        legacy = _read_legacy_file(legacy_owner_file(owner))
        if legacy is None:
            return None
        _put(connection, owner, legacy)
        return _parse(legacy)


def save_payload(owner: str, payload: dict[str, Any]) -> None:
    path = database_path()
    if not path:
        return
    text = json.dumps(payload, ensure_ascii=False)
    with transaction(path) as connection:
        _put(connection, owner, text)
    # The save itself is committed; a backup problem must not make it look failed.
    try:
        backup_daily(path)
    except Exception:
        logger.exception("Daily backup of %s failed", path)


def copy_owner_data(connection: sqlite3.Connection, source: str, target: str) -> None:
    """Gives target a copy of source's data, inside the caller's transaction."""
    if connection.execute("SELECT 1 FROM workspace_data WHERE owner = ?", (target,)).fetchone():
        return
    row = connection.execute("SELECT payload FROM workspace_data WHERE owner = ?", (source,)).fetchone()
    text = row["payload"] if row is not None else _read_legacy_file(legacy_owner_file(source))
    if text is not None:
        _put(connection, target, text)


def history(owner: str) -> list[dict[str, Any]]:
    path = database_path()
    if not path or not path.exists():
        return []
    with transaction(path) as connection:
        rows = connection.execute(
            "SELECT id, saved_at, length(payload) AS size FROM workspace_history WHERE owner = ? ORDER BY id DESC",
            (owner,),
        ).fetchall()
    return [dict(row) for row in rows]


def restore_history(owner: str, history_id: int) -> dict[str, Any] | None:
    """Puts an earlier copy back as the current data (the current data is kept in history first)."""
    path = database_path()
    if not path:
        return None
    with transaction(path) as connection:
        row = connection.execute(
            "SELECT payload FROM workspace_history WHERE owner = ? AND id = ?", (owner, history_id)
        ).fetchone()
        if row is None:
            return None
        current = connection.execute("SELECT payload FROM workspace_data WHERE owner = ?", (owner,)).fetchone()
        if current is not None:
            _add_history(connection, owner, current["payload"])
        connection.execute(
            "INSERT INTO workspace_data (owner, payload, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(owner) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at",
            (owner, row["payload"], _now().isoformat()),
        )
        return _parse(row["payload"])


def _put(connection: sqlite3.Connection, owner: str, text: str) -> None:
    connection.execute(
        "INSERT INTO workspace_data (owner, payload, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(owner) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at",
        (owner, text, _now().isoformat()),
    )
    last = connection.execute(
        "SELECT saved_at FROM workspace_history WHERE owner = ? ORDER BY id DESC LIMIT 1", (owner,)
    ).fetchone()
    if last is None or datetime.fromisoformat(last["saved_at"]) <= _now() - HISTORY_INTERVAL:
        _add_history(connection, owner, text)


def _add_history(connection: sqlite3.Connection, owner: str, text: str) -> None:
    connection.execute(
        "INSERT INTO workspace_history (owner, payload, saved_at) VALUES (?, ?, ?)",
        (owner, text, _now().isoformat()),
    )
    connection.execute(
        "DELETE FROM workspace_history WHERE owner = ? AND id NOT IN "
        "(SELECT id FROM workspace_history WHERE owner = ? ORDER BY id DESC LIMIT ?)",
        (owner, owner, HISTORY_KEEP),
    )


def backup_daily(path: Path) -> Path | None:
    """Copies the whole database once a day into backups/, keeping the last two weeks."""
    backups = path.parent / "backups"
    target = backups / f"{path.stem}-{_now():%Y-%m-%d}.db"
    if target.exists():
        return None
    backups.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".db.partial")
    source = sqlite3.connect(path, timeout=30)
    try:
        destination = sqlite3.connect(partial)
        try:
            source.backup(destination)
        finally:
            destination.close()
    finally:
        source.close()
    os.replace(partial, target)
    for old in sorted(backups.glob(f"{path.stem}-*.db"))[:-BACKUP_KEEP_DAYS]:
        old.unlink(missing_ok=True)
    return target


def _read_legacy_file(path: Path | None) -> str | None:
    """The old file's text, or None when there is none. A file that exists but can't be read
    raises, so the caller fails (and can be retried) instead of carrying on without the data."""
    if not path or not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    try:
        json.loads(text)
    except json.JSONDecodeError:
        logger.warning("Ignoring unreadable JSON in %s", path)
        return None
    return text


def _parse(text: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None
