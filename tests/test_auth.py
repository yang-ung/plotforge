from __future__ import annotations

import json
import sqlite3

from fastapi.testclient import TestClient

import plotforge.workspaces as workspace_store
from plotforge.app import create_app

WRITING_URL = "/api/workspaces/royal-mystery/writings/episode_royal_01"


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    monkeypatch.delenv("PLOTFORGE_SIGNUP_CODE", raising=False)
    monkeypatch.delenv("PLOTFORGE_AUTH_DB_PATH", raising=False)
    workspace_store._reset_loaded_stores()


def _client() -> TestClient:
    return TestClient(create_app(require_login=True))


def _signup(client: TestClient, email: str, password: str = "password123", **extra) -> None:
    response = client.post("/api/auth/signup", json={"email": email, "password": password, **extra})
    assert response.status_code == 200, response.text


def _saved_payload(tmp_path, owner: str) -> dict:
    with sqlite3.connect(tmp_path / "plotforge.db") as connection:
        row = connection.execute("SELECT payload FROM workspace_data WHERE owner = ?", (owner,)).fetchone()
    return json.loads(row[0])


def _body(client: TestClient) -> str:
    writings = client.get("/api/workspaces/royal-mystery").json()["writings"]
    return next(item["body"] for item in writings if item["id"] == "episode_royal_01")


def test_signed_out_visitors_are_sent_to_login(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    client = _client()

    page = client.get("/", follow_redirects=False)
    assert page.status_code == 303
    assert page.headers["location"] == "/login"
    assert client.get("/api/workspaces").status_code == 401
    assert client.get("/login").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/api/auth/me").json() == {"login_required": True, "user": None}


def test_each_account_has_its_own_manuscripts(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    alice, bob = _client(), _client()
    _signup(alice, "alice@example.com", display_name="앨리스")
    _signup(bob, "bob@example.com")
    original = _body(bob)

    saved = alice.put(WRITING_URL, json={"title": "1화 · 독이 든 축배", "body": "앨리스의 원고"})
    assert saved.status_code == 200
    assert _body(alice) == "앨리스의 원고"
    assert _body(bob) == original

    # Survives a restart: each account's data is read back from its own file.
    workspace_store._reset_loaded_stores()
    assert _body(alice) == "앨리스의 원고"
    assert _body(bob) == original
    assert alice.get("/api/auth/me").json()["user"]["display_name"] == "앨리스"
    assert "앨리스" in alice.get("/").text


def test_login_logout_and_wrong_password(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    client = _client()
    _signup(client, "Writer@Example.com")
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/workspaces").status_code == 401

    wrong = client.post("/api/auth/login", json={"email": "writer@example.com", "password": "nope-nope"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "이메일 또는 비밀번호가 맞지 않아요."
    unknown = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "password123"})
    assert unknown.json()["detail"] == wrong.json()["detail"]

    assert client.post("/api/auth/login", json={"email": " WRITER@example.com", "password": "password123"}).status_code == 200
    assert client.get("/api/workspaces").status_code == 200


def test_signup_validation(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    client = _client()
    assert client.post("/api/auth/signup", json={"email": "not-an-email", "password": "password123"}).status_code == 400
    short = client.post("/api/auth/signup", json={"email": "a@example.com", "password": "short"})
    assert short.status_code == 400
    assert "8자" in short.json()["detail"]
    _signup(client, "a@example.com")
    duplicate = _client().post("/api/auth/signup", json={"email": "A@example.com", "password": "password123"})
    assert duplicate.status_code == 400


def test_invite_code_gates_signup(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("PLOTFORGE_SIGNUP_CODE", "secret-code")
    client = _client()
    assert "초대 코드" in client.get("/login").text
    assert client.post("/api/auth/signup", json={"email": "a@example.com", "password": "password123"}).status_code == 400
    _signup(client, "a@example.com", invite_code="secret-code")


def test_first_account_inherits_existing_single_user_data(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    legacy = TestClient(create_app(require_login=False))
    assert legacy.put(WRITING_URL, json={"title": "1화 · 독이 든 축배", "body": "로그인 전 원고"}).status_code == 200
    assert _saved_payload(tmp_path, "")["writing_overrides"]

    owner, guest = _client(), _client()
    _signup(owner, "owner@example.com")
    _signup(guest, "guest@example.com")
    assert _body(owner) == "로그인 전 원고"
    assert _body(guest) != "로그인 전 원고"


def test_non_ascii_invite_code_is_compared_safely(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    monkeypatch.setenv("PLOTFORGE_SIGNUP_CODE", "소설쓰기")
    client = _client()
    wrong = client.post("/api/auth/signup", json={"email": "a@example.com", "password": "password123", "invite_code": "틀림"})
    assert wrong.status_code == 400
    _signup(client, "a@example.com", invite_code="소설쓰기")


def test_concurrent_saves_of_one_account_all_land(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    from concurrent.futures import ThreadPoolExecutor

    client = _client()
    _signup(client, "a@example.com")

    def save(index: int) -> int:
        url = f"/api/workspaces/royal-mystery/writings/episode_royal_0{1 + index % 2}"
        return client.put(url, json={"title": f"{1 + index % 2}화 · 제목", "body": f"원고 {index}"}).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert set(pool.map(save, range(16))) == {200}
    workspace_store._reset_loaded_stores()
    bodies = {item["id"]: item["body"] for item in client.get("/api/workspaces/royal-mystery").json()["writings"]}
    assert bodies["episode_royal_01"].startswith("원고 ")
    assert bodies["episode_royal_02"].startswith("원고 ")


def test_a_save_is_not_lost_when_another_request_reloads(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    client = _client()
    _signup(client, "a@example.com")
    assert client.put(WRITING_URL, json={"title": "1화 · 독이 든 축배", "body": "첫 저장"}).status_code == 200
    # Another request's registry build must not pull older saved contents over newer memory.
    with sqlite3.connect(tmp_path / "plotforge.db") as connection:
        connection.execute("UPDATE workspace_data SET payload = replace(payload, '첫 저장', '디스크의 옛 내용')")
    assert _body(client) == "첫 저장"


def test_failed_data_adoption_rolls_back_the_first_signup(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    legacy = TestClient(create_app(require_login=False))
    assert legacy.put(WRITING_URL, json={"title": "1화 · 독이 든 축배", "body": "로그인 전 원고"}).status_code == 200

    import plotforge.auth as auth

    def broken_copy(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(auth.storage, "copy_owner_data", broken_copy)
    failing = TestClient(create_app(require_login=True), raise_server_exceptions=False)
    assert failing.post("/api/auth/signup", json={"email": "owner@example.com", "password": "password123"}).status_code == 500
    owner = _client()
    monkeypatch.undo()
    _setup(tmp_path, monkeypatch)

    _signup(owner, "owner@example.com")
    assert _body(owner) == "로그인 전 원고"


def test_repeated_wrong_passwords_are_slowed_down(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)
    client = _client()
    _signup(client, "writer@example.com")
    client.post("/api/auth/logout")

    for _ in range(5):
        wrong = client.post("/api/auth/login", json={"email": "writer@example.com", "password": "wrong-pass"})
        assert wrong.status_code == 401
    blocked = client.post("/api/auth/login", json={"email": "writer@example.com", "password": "password123"})
    assert blocked.status_code == 429
    assert "분 뒤에 다시" in blocked.json()["detail"]

    # Someone else (another address) can still log in to their own account.
    other = client.post(
        "/api/auth/login",
        json={"email": "writer@example.com", "password": "password123"},
        headers={"x-forwarded-for": "203.0.113.9"},
    )
    assert other.status_code == 200


def test_attempt_limiter_window_expires() -> None:
    from plotforge.auth import AttemptLimiter, TooManyAttempts

    now = [0.0]
    limiter = AttemptLimiter(max_failures=2, window_seconds=60, clock=lambda: now[0])
    limiter.fail("k")
    limiter.fail("k")
    try:
        limiter.check("k")
    except TooManyAttempts:
        pass
    else:
        raise AssertionError("expected a cool-down")
    now[0] = 61
    limiter.check("k")
    limiter.fail("k")
    limiter.clear("k")
    limiter.check("k")
