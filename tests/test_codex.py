from __future__ import annotations

import json

from fastapi.testclient import TestClient

from plotforge.app import create_app
from plotforge.codex import (
    CodexGenerateRequest,
    CodexGenerationResult,
    CodexStatus,
    GeneratedScene,
    GeneratedSetting,
    PlotForgeCodexService,
    ScenePlan,
    SceneReview,
    SceneWorkflowResult,
    extract_json_object,
)


class StubCodexService:
    def status(self) -> CodexStatus:
        return CodexStatus(
            connected=True,
            provider="openai-codex",
            source="test-stub",
            base_url="https://chatgpt.com/backend-api/codex",
            default_model="gpt-test",
            available_models=["gpt-test", "gpt-test-mini"],
            auth_mode="chatgpt",
        )

    def generate(self, request: CodexGenerateRequest, *, workspace):
        if request.mode == "setting":
            return CodexGenerationResult(
                mode="setting",
                model="gpt-test",
                raw_text="설정 초안",
                setting=GeneratedSetting(
                    title="잿빛 왕국",
                    premise="왕권 공백 이후 진실을 추적하는 궁정 미스터리",
                    world_rules=["왕실 문장은 피의 계약과 연결된다"],
                    factions=["북부 귀족 연합"],
                    places=["잿빛 궁정"],
                    plot_hooks=["왕의 유언장은 위조되었다"],
                ),
            )
        return CodexGenerationResult(
            mode="scene",
            model="gpt-test",
            raw_text="장면 초안",
            scene=GeneratedScene(
                title="북문에서의 추궁",
                summary="아린이 북문에서 생존 증인을 압박한다.",
                draft="비가 내리는 북문 아래에서 아린은 끝내 질문을 던졌다.",
                continuity_notes=["시온은 5장 이후 사망 이벤트와 충돌하지 않도록 시점을 조정한다."],
                suggested_revealed_facts=["왕은 독살되었다"],
            ),
        )

    def generate_scene_workflow(self, request, *, workspace):
        return SceneWorkflowResult(
            scene_id=request.scene_id,
            model="gpt-test",
            plan=ScenePlan(
                objective="아린이 시온을 압박해 독살 정황을 끌어낸다.",
                beats=["북문 도착", "압박", "흔들리는 증언"],
                must_include=["비", "죄책감", "독살 암시"],
                continuity_watchouts=["시온은 chapter 5 이후 사망한다."],
            ),
            draft=GeneratedScene(
                title="북문에서의 추궁",
                summary="아린이 북문에서 시온의 죄책감을 흔든다.",
                draft="나는 젖은 망토를 움켜쥔 채 시온에게 한 걸음 다가섰다.",
                continuity_notes=["시온은 아직 살아 있어야 한다."],
                suggested_revealed_facts=["왕은 독살되었다"],
            ),
            review=SceneReview(
                verdict="revise",
                strengths=["긴장감 있는 대면 구도"],
                revision_notes=["아린의 내적 독백을 조금 더 늘린다."],
                validation_issues=[
                    {
                        "code": "pov_knowledge_leak",
                        "scene_id": request.scene_id,
                        "entity_id": "char_arin",
                        "fact": "아린은 왕의 사생아다",
                        "chapter": 4,
                    }
                ],
            ),
            raw_plan_text="planner raw",
            raw_draft_text="writer raw",
            raw_review_text="critic raw",
        )


def test_codex_status_endpoint_reports_connection_metadata() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.get("/api/ai/codex/status")

    assert response.status_code == 200
    assert response.json() == {
        "connected": True,
        "provider": "openai-codex",
        "source": "test-stub",
        "base_url": "https://chatgpt.com/backend-api/codex",
        "default_model": "gpt-test",
        "available_models": ["gpt-test", "gpt-test-mini"],
        "auth_mode": "chatgpt",
        "error": None,
    }


def test_generate_setting_endpoint_returns_structured_setting_draft() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/generate",
        json={
            "mode": "setting",
            "prompt": "왕위 계승 전쟁과 혈통 비밀이 얽힌 판타지 왕국 설정을 만들어줘.",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "setting"
    assert payload["model"] == "gpt-test"
    assert payload["setting"]["title"] == "잿빛 왕국"
    assert payload["setting"]["plot_hooks"] == ["왕의 유언장은 위조되었다"]
    assert payload["scene"] is None


def test_generate_scene_endpoint_returns_structured_scene_draft() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/generate",
        json={
            "mode": "scene",
            "prompt": "아린이 북문에서 시온을 추궁하는 장면을 써줘.",
            "chapter": 4,
            "pov_character_id": "char_arin",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "scene"
    assert payload["scene"]["title"] == "북문에서의 추궁"
    assert payload["scene"]["continuity_notes"]
    assert payload["setting"] is None


def test_generate_scene_workflow_endpoint_returns_multi_agent_payload() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/workflows/scene",
        json={
            "scene_id": "scene_gate",
            "prompt": "아린의 죄책감과 시온의 동요를 더 강하게 드러내줘.",
            "model": "gpt-test",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["scene_id"] == "scene_gate"
    assert payload["model"] == "gpt-test"
    assert payload["plan"]["objective"]
    assert payload["plan"]["beats"]
    assert payload["draft"]["draft"]
    assert payload["review"]["verdict"] == "revise"
    assert payload["review"]["validation_issues"][0]["code"] == "pov_knowledge_leak"


def test_generate_scene_workflow_requires_known_scene() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/workflows/scene",
        json={
            "scene_id": "missing_scene",
            "prompt": "장면을 다시 써줘.",
            "model": "gpt-test",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "scene not found"


class WorkflowModelService(PlotForgeCodexService):
    def status(self) -> CodexStatus:
        return CodexStatus(connected=True, default_model="gpt-5.5", available_models=["gpt-5.5", "gpt-5.4-mini"])


def test_workflow_model_prefers_fast_model_when_unspecified() -> None:
    service = WorkflowModelService()

    chosen = service._resolve_workflow_model(None, models=["gpt-5.5", "gpt-5.4-mini"])

    assert chosen == "gpt-5.4-mini"

def test_generate_scene_requires_chapter_and_pov_character() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/generate",
        json={
            "mode": "scene",
            "prompt": "장면을 써줘.",
        },
    )

    assert response.status_code == 422


def test_extract_json_object_reads_fenced_json_payload() -> None:
    raw = """생성 결과입니다.\n```json\n{\n  \"title\": \"잿빛 왕국\",\n  \"premise\": \"왕권 공백 이후의 미스터리\"\n}\n```"""

    parsed = extract_json_object(raw)

    assert parsed == {"title": "잿빛 왕국", "premise": "왕권 공백 이후의 미스터리"}


def test_codex_status_can_fall_back_to_auth_json_without_hermes_module(tmp_path, monkeypatch) -> None:
    auth_path = tmp_path / "auth.json"
    auth_path.write_text(
        json.dumps(
            {
                "providers": {
                    "openai-codex": {
                        "auth_mode": "chatgpt",
                    }
                },
                "credential_pool": {
                    "openai-codex": [
                        {
                            "source": "fixture-auth-json",
                            "access_token": "***",
                            "base_url": "https://chatgpt.com/backend-api/codex",
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("PLOTFORGE_HERMES_AUTH_PATH", str(auth_path))

    service = PlotForgeCodexService(hermes_auth_available=False)
    status = service.status()

    assert status.connected is True
    assert status.source == "fixture-auth-json"
    assert status.base_url == "https://chatgpt.com/backend-api/codex"
    assert status.auth_mode == "chatgpt"
    assert status.available_models
