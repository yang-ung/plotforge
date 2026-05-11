from __future__ import annotations

import json

from fastapi.testclient import TestClient

from plotforge.app import app, create_app
from plotforge.ontology import build_demo_workspace


client = TestClient(app)


def test_homepage_serves_plotforge_ui() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "PlotForge" in response.text
    assert "장편 집필·설정 관리 작업실" in response.text


def test_workspace_endpoint_returns_demo_entities_scenes_and_issues() -> None:
    response = client.get("/api/workspace")

    assert response.status_code == 200
    payload = response.json()
    assert payload["project"]["name"] == "왕궁 독살 미스터리"
    assert payload["summary"]["entity_count"] >= 4
    assert payload["summary"]["scene_count"] >= 2
    assert any(scene["id"] == "scene_gate" for scene in payload["scenes"])
    assert not any(issue["code"] == "dead_participant" for issue in payload["scene_validation_issues"])
    assert any(issue["code"] == "pov_knowledge_leak" for issue in payload["scene_validation_issues"])
    assert {event["name"] for event in payload["events"]} == {"왕의 독살 사건"}


def test_scene_validation_endpoint_filters_by_scene() -> None:
    response = client.get("/api/scenes/scene_gate/validation")

    assert response.status_code == 200
    payload = response.json()
    assert payload["scene_id"] == "scene_gate"
    assert {issue["code"] for issue in payload["issues"]} == {"pov_knowledge_leak"}


def test_scene_validation_endpoint_returns_404_for_unknown_scene() -> None:
    response = client.get("/api/scenes/missing-scene/validation")

    assert response.status_code == 404
    assert response.json()["detail"] == "scene not found"


def test_health_endpoint_reports_loaded_workspace() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "workspace": "왕궁 독살 미스터리"}


def test_homepage_includes_multi_agent_scene_workroom_panel() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "다중 에이전트 장면 워크플로우" in response.text
    assert "scene-workflow-form" in response.text


def test_create_app_can_load_workspace_from_json_file(tmp_path) -> None:
    workspace = build_demo_workspace()
    payload = workspace.model_dump(mode="json")
    payload["project"]["name"] = "OCI Workspace"
    payload["project"]["focus"] = "deployed configuration"
    workspace_path = tmp_path / "workspace.json"
    workspace_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    app = create_app(workspace_json_path=workspace_path)
    local_client = TestClient(app)

    response = local_client.get("/api/workspace")

    assert response.status_code == 200
    assert response.json()["project"]["name"] == "OCI Workspace"
