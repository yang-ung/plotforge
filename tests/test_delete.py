from __future__ import annotations

from fastapi.testclient import TestClient

import plotforge.workspaces as workspace_store
from plotforge.app import create_app


def _client(tmp_path, monkeypatch) -> TestClient:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    monkeypatch.delenv("PLOTFORGE_DB_PATH", raising=False)
    monkeypatch.delenv("PLOTFORGE_AUTH_DB_PATH", raising=False)
    workspace_store._reset_loaded_stores()
    return TestClient(create_app(require_login=False))


def _ids(client: TestClient) -> list[str]:
    return [item["id"] for item in client.get("/api/workspaces").json()["workspaces"]]


def _writing_ids(client: TestClient, workspace_id: str) -> list[str]:
    return [item["id"] for item in client.get(f"/api/workspaces/{workspace_id}").json()["writings"]]


def _restart() -> None:
    workspace_store._reset_loaded_stores()


def test_deleting_a_sample_work_hides_it_and_survives_restart(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    assert client.delete("/api/workspaces/star-archive").status_code == 200
    assert "star-archive" not in _ids(client)
    _restart()
    assert "star-archive" not in _ids(client)
    # The last remaining work can't be deleted.
    refused = client.delete("/api/workspaces/royal-mystery")
    assert refused.status_code == 400
    assert "하나는" in refused.json()["detail"]
    assert client.delete("/api/workspaces/star-archive").status_code == 404


def test_deleting_a_created_work_removes_its_data(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    created = client.post("/api/workspaces", json={"name": "지울 작품", "premise": "p", "genre": "g", "focus": "f"}).json()
    workspace_id = created["id"]
    writing_id = created["writings"][0]["id"]
    client.put(f"/api/workspaces/{workspace_id}/writings/{writing_id}", json={"title": "1화", "body": "본문"})
    assert client.delete(f"/api/workspaces/{workspace_id}").status_code == 200
    _restart()
    assert workspace_id not in _ids(client)
    assert client.get(f"/api/workspaces/{workspace_id}").status_code == 404


def test_deleting_episodes(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    added = client.post("/api/workspaces/royal-mystery/writings", json={}).json()["writing"]["id"]

    assert client.delete(f"/api/workspaces/royal-mystery/writings/{added}").status_code == 200
    assert client.delete("/api/workspaces/royal-mystery/writings/episode_royal_02").status_code == 200
    _restart()
    assert _writing_ids(client, "royal-mystery") == ["episode_royal_01"]
    assert client.put(
        "/api/workspaces/royal-mystery/writings/episode_royal_02", json={"title": "2화", "body": "x"}
    ).status_code == 404

    refused = client.delete("/api/workspaces/royal-mystery/writings/episode_royal_01")
    assert refused.status_code == 400
    assert client.delete("/api/workspaces/royal-mystery/writings/missing").status_code == 404

    # A new episode after a deletion gets a fresh id and stays visible.
    again = client.post("/api/workspaces/royal-mystery/writings", json={}).json()["writing"]["id"]
    assert again in _writing_ids(client, "royal-mystery")


def test_deleting_an_episode_of_a_created_work(tmp_path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    workspace_id = client.post("/api/workspaces", json={"name": "새 작품", "premise": "p", "genre": "g", "focus": "f"}).json()["id"]
    first = _writing_ids(client, workspace_id)[0]
    second = client.post(f"/api/workspaces/{workspace_id}/writings", json={}).json()["writing"]["id"]
    assert client.delete(f"/api/workspaces/{workspace_id}/writings/{first}").status_code == 200
    _restart()
    assert _writing_ids(client, workspace_id) == [second]
