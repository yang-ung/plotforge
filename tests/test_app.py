from __future__ import annotations

from fastapi.testclient import TestClient

from plotforge.app import app


client = TestClient(app)


def test_homepage_serves_plotforge_ui() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "PlotForge" in response.text
    assert "Story Ontology Workspace" in response.text


def test_workspace_endpoint_returns_demo_entities_scenes_and_issues() -> None:
    response = client.get("/api/workspace")

    assert response.status_code == 200
    payload = response.json()
    assert payload["project"]["name"] == "PlotForge Demo"
    assert payload["summary"]["entity_count"] >= 4
    assert payload["summary"]["scene_count"] >= 2
    assert any(scene["id"] == "scene_gate" for scene in payload["scenes"])
    assert any(issue["code"] == "dead_participant" for issue in payload["scene_validation_issues"])
    assert any(issue["code"] == "pov_knowledge_leak" for issue in payload["scene_validation_issues"])


def test_scene_validation_endpoint_filters_by_scene() -> None:
    response = client.get("/api/scenes/scene_gate/validation")

    assert response.status_code == 200
    payload = response.json()
    assert payload["scene_id"] == "scene_gate"
    assert {issue["code"] for issue in payload["issues"]} == {"dead_participant", "pov_knowledge_leak"}


def test_scene_validation_endpoint_returns_404_for_unknown_scene() -> None:
    response = client.get("/api/scenes/missing-scene/validation")

    assert response.status_code == 404
    assert response.json()["detail"] == "scene not found"
