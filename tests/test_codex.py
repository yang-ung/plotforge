from __future__ import annotations

import json
from pathlib import Path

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
    MarketWritingWorkflowResult,
    WorkspaceBlueprint,
    WorkspaceDesignResult,
    WorkspaceChatResult,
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

    def generate_workspace_design(self, request):
        return WorkspaceDesignResult(
            model="gpt-test",
            blueprint=WorkspaceBlueprint(
                title="안개 항구의 계약자들",
                premise="안개가 기억을 거래하는 항구 도시에서 실종된 계약서를 추적한다.",
                genre="어반 판타지 미스터리",
                focus="계약·기억·관계 변화 검증",
                characters=["서윤: 기억 감정사", "도겸: 항구 경비대장"],
                factions=["등대 조합", "밀수 계약단"],
                places=["안개 항구", "침묵의 등대"],
                core_relations=["서윤은 도겸을 불신하지만 사건 해결을 위해 협력한다."],
                initial_knowledge=["실종된 계약서는 살아 있는 기억을 담고 있다."],
                opening_scenes=["서윤이 빈 계약서에서 낯선 목소리를 듣는다."],
                plot_hooks=["등대 불빛이 꺼질 때마다 누군가의 기억이 사라진다."],
            ),
            sequence=["장르/독자 약속", "세계 규칙", "인물·세력·장소", "초기 온톨로지", "오프닝 후킹"],
            raw_text="workspace design raw",
        )


    def chat_about_workspace(self, request, *, workspace):
        return WorkspaceChatResult(
            workspace_id=request.workspace_id,
            model="gpt-test",
            answer="이 세계관은 기억 거래 규칙을 중심으로 확장하면 좋아요. 등대 조합의 대가 규칙을 추가하세요.",
            follow_up_questions=["기억 거래의 비용을 정할까요?", "주인공의 금기를 정할까요?"],
            proposed_additions=[
                {"kind": "knowledge", "target": "기억 거래 규칙", "detail": "거래된 기억은 등대 불빛 아래에서만 복원된다."}
            ],
            context_summary="안개 항구의 계약자들 설계안과 현재 워크스페이스 온톨로지를 함께 참조함",
            raw_text="workspace chat raw",
        )

    def generate_market_writing_workflow(self, request, *, workspace):
        return MarketWritingWorkflowResult(
            workspace_id="royal-mystery",
            model="gpt-test",
            market_research={
                "target_readers": ["궁정 암투를 좋아하는 성인 판타지 독자"],
                "comparable_patterns": ["독살 사건으로 시작해 혈통 비밀로 확장"],
                "reader_promises": ["매 회차 말미에 의심 대상을 하나씩 갱신"],
                "avoid_cliches": ["예언으로 모든 진실을 설명하지 않기"],
                "positioning": "온톨로지 검증으로 복선 누수를 줄이는 궁정 미스터리",
            },
            writing_strategy={
                "episode_goal": "2화에서 시온의 동요와 독살 단서를 강화한다.",
                "hook": "마지막 문장에 왕의 혈통 단서가 남는다.",
                "ontology_focus": ["아린", "시온", "왕은 독살되었다"],
                "beats": ["추궁", "회피", "단서 노출"],
            },
            draft={
                "title": "북문 아래의 추궁",
                "summary": "시장 조사 메타데이터와 온톨로지 제약을 반영한 2화 개정 초안",
                "draft": "북문 아래에서 아린은 시온의 침묵을 독살의 증거처럼 바라보았다.",
                "continuity_notes": ["아린은 아직 혈통 비밀을 확신하지 못한다."],
                "suggested_revealed_facts": ["왕은 독살되었다"],
            },
            editorial_update={
                "revision_direction": "후킹 문장을 강화하고 지식 공개 시점을 6장 이후로 유지한다.",
                "ontology_changes": [
                    {"kind": "modify", "target": "know_poisoned_king", "detail": "독자 공개는 유지하되 아린의 확신은 지연"}
                ],
                "line_edits": ["첫 문단의 설명을 행동으로 전환"],
                "validation_issues": [],
            },
            sequence=["시장 조사", "집필 전략", "온톨로지 기반 집필", "편집/온톨로지 업데이트"],
            raw_market_text="market raw",
            raw_strategy_text="strategy raw",
            raw_draft_text="draft raw",
            raw_editor_text="editor raw",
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


def test_generate_market_writing_workflow_returns_research_to_editor_sequence() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/workflows/market-writing",
        json={
            "workspace_id": "royal-mystery",
            "episode_id": "episode_royal_02",
            "prompt": "시장 조사 메타데이터를 확보한 뒤 2화를 개정하고 온톨로지 업데이트까지 제안해줘.",
            "model": "gpt-test",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["sequence"] == ["시장 조사", "집필 전략", "온톨로지 기반 집필", "편집/온톨로지 업데이트"]
    assert payload["market_research"]["target_readers"]
    assert payload["writing_strategy"]["ontology_focus"]
    assert "북문" in payload["draft"]["draft"]
    assert payload["editorial_update"]["ontology_changes"][0]["kind"] == "modify"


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


def test_docker_compose_mounts_live_hermes_oauth_state_for_codex_helper() -> None:
    compose = Path("docker-compose.yml").read_text(encoding="utf-8")

    assert "${HOME}/.hermes:/root/.hermes" in compose
    assert "${HOME}/.hermes/hermes-agent:/opt/hermes-agent:ro" in compose
    assert "/opt/plotforge-secrets/hermes" not in compose
    assert "/opt/plotforge-secrets/hermes-agent" not in compose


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


def test_ai_workspace_design_endpoint_returns_blueprint_sequence() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/workspaces/design",
        json={
            "prompt": "기억을 거래하는 항구 도시 어반 판타지 세계관을 만들어줘.",
            "model": "gpt-test",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "gpt-test"
    assert payload["sequence"] == ["장르/독자 약속", "세계 규칙", "인물·세력·장소", "초기 온톨로지", "오프닝 후킹"]
    assert payload["blueprint"]["title"] == "안개 항구의 계약자들"
    assert payload["blueprint"]["characters"]
    assert payload["blueprint"]["core_relations"]


def test_create_workspace_from_blueprint_makes_selectable_workspace() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    create_response = client.post(
        "/api/workspaces",
        json={
            "name": "안개 항구의 계약자들",
            "premise": "안개가 기억을 거래하는 항구 도시에서 실종된 계약서를 추적한다.",
            "genre": "어반 판타지 미스터리",
            "focus": "계약·기억·관계 변화 검증",
            "characters": ["서윤: 기억 감정사", "도겸: 항구 경비대장"],
            "factions": ["등대 조합"],
            "places": ["안개 항구"],
            "core_relations": ["서윤은 도겸을 불신하지만 사건 해결을 위해 협력한다."],
            "initial_knowledge": ["실종된 계약서는 살아 있는 기억을 담고 있다."],
            "opening_scenes": ["서윤이 빈 계약서에서 낯선 목소리를 듣는다."],
            "plot_hooks": ["등대 불빛이 꺼질 때마다 누군가의 기억이 사라진다."],
        },
    )

    assert create_response.status_code == 200
    created = create_response.json()
    workspace_id = created["id"]
    assert created["project"]["name"] == "안개 항구의 계약자들"
    assert created["entities"]
    assert created["graph"]["nodes"]
    assert created["writings"][0]["title"].startswith("1화")

    index = client.get("/api/workspaces").json()
    assert any(item["id"] == workspace_id and item["name"] == "안개 항구의 계약자들" for item in index["workspaces"])
    detail = client.get(f"/api/workspaces/{workspace_id}").json()
    assert detail["project"]["premise"].startswith("안개가 기억을 거래")


def test_created_workspace_persists_to_configured_runtime_file(tmp_path, monkeypatch) -> None:
    from plotforge import workspaces as workspace_module

    storage_path = tmp_path / "custom_workspaces.json"
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(storage_path))
    workspace_module._CUSTOM_WORKSPACES.clear()

    client = TestClient(create_app(codex_service=StubCodexService()))
    response = client.post(
        "/api/workspaces",
        json={
            "name": "영속 항구",
            "premise": "재시작 후에도 남아야 하는 세계관",
            "genre": "미스터리",
            "focus": "영속성 검증",
        },
    )
    assert response.status_code == 200
    workspace_id = response.json()["id"]
    assert (tmp_path / "plotforge.db").exists()

    workspace_module._reset_loaded_stores()  # a restart: memory is gone, only the database remains
    fresh_client = TestClient(create_app(codex_service=StubCodexService()))
    detail = fresh_client.get(f"/api/workspaces/{workspace_id}")

    assert detail.status_code == 200
    assert detail.json()["project"]["name"] == "영속 항구"


def test_workspace_chat_endpoint_answers_against_existing_workspace_and_artifact() -> None:
    app = create_app(codex_service=StubCodexService())
    client = TestClient(app)

    response = client.post(
        "/api/ai/workspaces/chat",
        json={
            "workspace_id": "royal-mystery",
            "prompt": "방금 만든 세계관에서 기억 거래 규칙을 더 추가해줘.",
            "model": "gpt-test",
            "artifact_type": "workspace_blueprint",
            "artifact_payload": {
                "title": "안개 항구의 계약자들",
                "premise": "안개가 기억을 거래하는 항구 도시",
                "initial_knowledge": ["실종된 계약서는 살아 있는 기억을 담고 있다."],
            },
            "conversation_history": [
                {"role": "assistant", "content": "새 워크스페이스 설계안을 만들었습니다."},
                {"role": "user", "content": "기억 거래 규칙이 더 필요해."},
            ],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["workspace_id"] == "royal-mystery"
    assert "기억 거래" in payload["answer"]
    assert payload["proposed_additions"][0]["kind"] == "knowledge"
    assert payload["follow_up_questions"]
    assert "현재 워크스페이스" in payload["context_summary"]


def test_workspace_chat_requires_known_workspace() -> None:
    client = TestClient(create_app(codex_service=StubCodexService()))

    response = client.post(
        "/api/ai/workspaces/chat",
        json={"workspace_id": "missing", "prompt": "이전 설계안에 대해 질문", "model": "gpt-test"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "workspace not found"


def test_openai_api_key_is_used_instead_of_hermes_login(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("PLOTFORGE_CODEX_MODEL", "gpt-test")
    monkeypatch.setenv("PLOTFORGE_HERMES_AUTH_PATH", "/nonexistent/auth.json")

    service = PlotForgeCodexService()
    status = service.status()

    assert status.connected is True
    assert status.provider == "openai"
    assert status.source == "api-key"
    assert status.base_url == "https://api.openai.com/v1"
    assert status.default_model == "gpt-test"


def test_without_api_key_or_hermes_login_ai_reports_not_connected(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PLOTFORGE_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("PLOTFORGE_HERMES_AUTH_PATH", "/nonexistent/auth.json")
    monkeypatch.setenv("PLOTFORGE_CODEX_AUTH_PATH", "/nonexistent/codex-auth.json")

    status = PlotForgeCodexService(hermes_auth_available=False).status()

    assert status.connected is False


def _fake_jwt(exp: float) -> str:
    import base64

    body = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def test_codex_cli_login_is_used_when_no_hermes_login(tmp_path, monkeypatch) -> None:
    import time

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PLOTFORGE_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("PLOTFORGE_HERMES_AUTH_PATH", "/nonexistent/auth.json")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    (tmp_path / "auth.json").write_text(
        json.dumps({"auth_mode": "chatgpt", "tokens": {"access_token": _fake_jwt(time.time() + 3600), "account_id": "acct-1"}}),
        encoding="utf-8",
    )
    (tmp_path / "models_cache.json").write_text(
        json.dumps({"models": [{"slug": "gpt-hidden", "visibility": "hide"}, {"slug": "gpt-listed", "visibility": "list"}]}),
        encoding="utf-8",
    )

    service = PlotForgeCodexService(hermes_auth_available=False)
    status = service.status()

    assert status.connected is True
    assert status.source == "codex-cli"
    assert status.base_url == "https://chatgpt.com/backend-api/codex"
    assert status.available_models == ["gpt-listed"]
    assert service._get_runtime()["account_id"] == "acct-1"


def test_codex_cli_login_refreshes_expiring_token(tmp_path, monkeypatch) -> None:
    import time

    import plotforge.codex as codex_module

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PLOTFORGE_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("PLOTFORGE_HERMES_AUTH_PATH", "/nonexistent/auth.json")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    auth_path = tmp_path / "auth.json"
    auth_path.write_text(
        json.dumps({"auth_mode": "chatgpt", "tokens": {"access_token": _fake_jwt(time.time() - 10), "refresh_token": "r-old"}}),
        encoding="utf-8",
    )
    new_token = _fake_jwt(time.time() + 3600)

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"access_token": new_token, "refresh_token": "r-new"}

    sent: dict = {}

    def fake_post(url, json=None, timeout=None):
        sent.update(json)
        return FakeResponse()

    monkeypatch.setattr(codex_module.httpx, "post", fake_post)

    runtime = codex_module._load_runtime_from_codex_auth()

    assert sent["refresh_token"] == "r-old"
    assert runtime["api_key"] == new_token
    saved = json.loads(auth_path.read_text(encoding="utf-8"))
    assert saved["tokens"]["refresh_token"] == "r-new"
    assert saved["tokens"]["access_token"] == new_token


def test_codex_cli_refresh_skips_when_token_already_refreshed(tmp_path, monkeypatch) -> None:
    import time

    import plotforge.codex as codex_module

    auth_path = tmp_path / "auth.json"
    fresh = _fake_jwt(time.time() + 3600)
    auth_path.write_text(json.dumps({"tokens": {"access_token": fresh, "refresh_token": "r"}}), encoding="utf-8")

    def fail_post(*args, **kwargs):
        raise AssertionError("should not refresh again")

    monkeypatch.setattr(codex_module.httpx, "post", fail_post)

    data = codex_module._refresh_codex_tokens_locked(auth_path)

    assert data["tokens"]["access_token"] == fresh


def test_codex_cli_refresh_uses_cli_result_when_refresh_token_was_already_used(tmp_path, monkeypatch) -> None:
    import time

    import plotforge.codex as codex_module

    auth_path = tmp_path / "auth.json"
    auth_path.write_text(
        json.dumps({"tokens": {"access_token": _fake_jwt(time.time() - 10), "refresh_token": "r-old"}}), encoding="utf-8"
    )
    cli_token = _fake_jwt(time.time() + 3600)

    def cli_won_the_race(*args, **kwargs):
        auth_path.write_text(json.dumps({"tokens": {"access_token": cli_token, "refresh_token": "r-cli"}}), encoding="utf-8")
        request = codex_module.httpx.Request("POST", codex_module.CODEX_OAUTH_TOKEN_URL)
        raise codex_module.httpx.HTTPStatusError("reused", request=request, response=codex_module.httpx.Response(401, request=request))

    monkeypatch.setattr(codex_module.httpx, "post", cli_won_the_race)

    data = codex_module._refresh_codex_tokens_locked(auth_path)

    assert data["tokens"]["access_token"] == cli_token


def test_codex_cli_refresh_leaves_a_new_login_untouched(tmp_path, monkeypatch) -> None:
    import time

    import plotforge.codex as codex_module

    auth_path = tmp_path / "auth.json"
    auth_path.write_text(
        json.dumps({"tokens": {"access_token": _fake_jwt(time.time() - 10), "refresh_token": "r-old", "account_id": "old"}}),
        encoding="utf-8",
    )
    new_login = {"tokens": {"access_token": _fake_jwt(time.time() + 3600), "refresh_token": "r-other", "account_id": "new"}}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            auth_path.write_text(json.dumps(new_login), encoding="utf-8")
            return {"access_token": _fake_jwt(time.time() + 3600), "refresh_token": "r-mine"}

    monkeypatch.setattr(codex_module.httpx, "post", lambda *a, **k: FakeResponse())

    data = codex_module._refresh_codex_tokens_locked(auth_path)

    assert data["tokens"]["refresh_token"] == "r-mine"
    assert json.loads(auth_path.read_text(encoding="utf-8")) == new_login


def test_codex_cli_refresh_waits_for_cli_to_save_its_refresh(tmp_path, monkeypatch) -> None:
    import threading
    import time

    import plotforge.codex as codex_module

    auth_path = tmp_path / "auth.json"
    auth_path.write_text(
        json.dumps({"tokens": {"access_token": _fake_jwt(time.time() - 10), "refresh_token": "r-old"}}), encoding="utf-8"
    )
    cli_token = _fake_jwt(time.time() + 3600)

    def cli_saves_later(*args, **kwargs):
        threading.Timer(
            1.0,
            lambda: auth_path.write_text(json.dumps({"tokens": {"access_token": cli_token, "refresh_token": "r-cli"}}), encoding="utf-8"),
        ).start()
        request = codex_module.httpx.Request("POST", codex_module.CODEX_OAUTH_TOKEN_URL)
        raise codex_module.httpx.HTTPStatusError("reused", request=request, response=codex_module.httpx.Response(401, request=request))

    monkeypatch.setattr(codex_module.httpx, "post", cli_saves_later)

    data = codex_module._refresh_codex_tokens_locked(auth_path)

    assert data["tokens"]["access_token"] == cli_token


def test_codex_cli_model_list_follows_the_cli_cache(tmp_path, monkeypatch) -> None:
    import time

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PLOTFORGE_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("PLOTFORGE_HERMES_AUTH_PATH", "/nonexistent/auth.json")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    (tmp_path / "auth.json").write_text(json.dumps({"tokens": {"access_token": _fake_jwt(time.time() + 3600)}}), encoding="utf-8")
    cache = tmp_path / "models_cache.json"
    cache.write_text(json.dumps({"models": [{"slug": "gpt-a", "visibility": "list"}]}), encoding="utf-8")
    service = PlotForgeCodexService(hermes_auth_available=False)
    assert service.status().available_models == ["gpt-a"]

    cache.write_text(json.dumps({"models": [{"slug": "gpt-b", "visibility": "list"}]}), encoding="utf-8")

    assert service.status().available_models == ["gpt-b"]
