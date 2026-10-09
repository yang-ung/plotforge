from __future__ import annotations

import json
import sqlite3
from datetime import timedelta

from fastapi.testclient import TestClient

import plotforge.storage as storage
import plotforge.workspaces as workspace_store
from plotforge.app import create_app

WRITING_URL = "/api/workspaces/royal-mystery/writings/episode_royal_01"


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    monkeypatch.delenv("PLOTFORGE_SIGNUP_CODE", raising=False)
    monkeypatch.delenv("PLOTFORGE_DB_PATH", raising=False)
    monkeypatch.delenv("PLOTFORGE_AUTH_DB_PATH", raising=False)
    workspace_store._reset_loaded_stores()


def _old_json_file(tmp_path, body: str) -> None:
    payload = {"writing_overrides": {"royal-mystery": {"episode_royal_01": {"title": "1화", "body": body}}}}
    (tmp_path / "custom_workspaces.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _body(client: TestClient) -> str:
    writings = client.get("/api/workspaces/royal-mystery").json()["writings"]
    return next(item["body"] for item in writings if item["id"] == "episode_royal_01")


def test_old_json_file_moves_into_the_database(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    _old_json_file(tmp_path, "예전 파일의 원고")
    client = TestClient(create_app(require_login=False))

    assert _body(client) == "예전 파일의 원고"
    assert client.put(WRITING_URL, json={"title": "1화", "body": "고친 원고"}).status_code == 200

    # The file is left alone; the database is now the copy that counts.
    assert "예전 파일의 원고" in (tmp_path / "custom_workspaces.json").read_text(encoding="utf-8")
    workspace_store._reset_loaded_stores()
    assert _body(client) == "고친 원고"


def test_first_account_inherits_the_old_json_file(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    _old_json_file(tmp_path, "로그인 전 원고")
    owner = TestClient(create_app(require_login=True))
    response = owner.post("/api/auth/signup", json={"email": "owner@example.com", "password": "password123"})
    assert response.status_code == 200
    assert _body(owner) == "로그인 전 원고"


def test_history_keeps_a_copy_every_interval_and_restores(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    clock = [storage._now()]
    monkeypatch.setattr(storage, "_now", lambda: clock[0])

    storage.save_payload("u1", {"v": 1})
    storage.save_payload("u1", {"v": 2})  # within the interval: no new copy
    clock[0] += storage.HISTORY_INTERVAL + timedelta(seconds=1)
    storage.save_payload("u1", {"v": 3})

    entries = storage.history("u1")
    assert len(entries) == 2
    first_copy = entries[-1]["id"]
    assert storage.restore_history("u1", first_copy) == {"v": 1}
    assert storage.load_payload("u1") == {"v": 1}
    # The data that was replaced is kept, so a restore can itself be undone.
    assert len(storage.history("u1")) == 3
    assert storage.restore_history("u1", 99999) is None


def test_history_is_trimmed(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    clock = [storage._now()]
    monkeypatch.setattr(storage, "_now", lambda: clock[0])
    monkeypatch.setattr(storage, "HISTORY_KEEP", 3)
    for version in range(6):
        storage.save_payload("u1", {"v": version})
        clock[0] += storage.HISTORY_INTERVAL + timedelta(seconds=1)
    assert len(storage.history("u1")) == 3


def test_daily_backup_is_written_once_a_day_and_old_ones_pruned(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    clock = [storage._now()]
    monkeypatch.setattr(storage, "_now", lambda: clock[0])
    monkeypatch.setattr(storage, "BACKUP_KEEP_DAYS", 2)

    for _ in range(4):
        storage.save_payload("u1", {"day": clock[0].isoformat()})
        storage.save_payload("u1", {"day": clock[0].isoformat()})
        clock[0] += timedelta(days=1)

    backups = sorted((tmp_path / "backups").glob("plotforge-*.db"))
    assert len(backups) == 2
    assert not list((tmp_path / "backups").glob("*.partial"))
    with sqlite3.connect(backups[-1]) as connection:
        assert connection.execute("SELECT count(*) FROM workspace_data").fetchone()[0] == 1


def test_nothing_is_saved_without_a_data_directory(monkeypatch) -> None:
    monkeypatch.delenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", raising=False)
    monkeypatch.delenv("PLOTFORGE_DB_PATH", raising=False)
    monkeypatch.delenv("PLOTFORGE_AUTH_DB_PATH", raising=False)
    monkeypatch.setattr(storage, "data_dir", lambda: None)
    assert storage.database_path() is None
    storage.save_payload("u1", {"v": 1})
    assert storage.load_payload("u1") is None


def test_a_failed_backup_does_not_fail_the_save(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)

    def broken_backup(path):
        raise OSError("backups/ is read-only")

    monkeypatch.setattr(storage, "backup_daily", broken_backup)
    storage.save_payload("u1", {"v": 1})
    assert storage.load_payload("u1") == {"v": 1}


def test_first_signup_is_rolled_back_when_the_old_file_cannot_be_read(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    _old_json_file(tmp_path, "로그인 전 원고")
    real_read_text = type(tmp_path).read_text

    def flaky_read_text(self, *args, **kwargs):
        if self.name == "custom_workspaces.json":
            raise PermissionError("not yet")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(type(tmp_path), "read_text", flaky_read_text)
    failing = TestClient(create_app(require_login=True), raise_server_exceptions=False)
    signup = {"email": "owner@example.com", "password": "password123"}
    assert failing.post("/api/auth/signup", json=signup).status_code == 500
    monkeypatch.setattr(type(tmp_path), "read_text", real_read_text)

    owner = TestClient(create_app(require_login=True))
    assert owner.post("/api/auth/signup", json=signup).status_code == 200
    assert _body(owner) == "로그인 전 원고"
