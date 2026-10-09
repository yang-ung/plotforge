from __future__ import annotations

from fastapi.testclient import TestClient

from plotforge import workspaces as workspace_store
from plotforge.app import create_app


def test_workspaces_endpoint_lists_separate_korean_workspaces() -> None:
    client = TestClient(create_app())

    response = client.get("/api/workspaces")

    assert response.status_code == 200
    payload = response.json()
    ids = {item["id"] for item in payload["workspaces"]}
    assert {"royal-mystery", "star-archive"}.issubset(ids)
    names = {item["name"] for item in payload["workspaces"]}
    assert "왕궁 독살 미스터리" in names
    assert "별의 기록 보관소" in names
    assert all(item["summary"]["entity_count"] > 0 for item in payload["workspaces"])


def test_workspace_detail_contains_distinct_story_content_and_writing_impacts() -> None:
    client = TestClient(create_app())

    royal = client.get("/api/workspaces/royal-mystery").json()
    star = client.get("/api/workspaces/star-archive").json()

    assert royal["project"]["name"] == "왕궁 독살 미스터리"
    assert star["project"]["name"] == "별의 기록 보관소"
    assert {entity["name"] for entity in royal["entities"]}.isdisjoint({entity["name"] for entity in star["entities"]})
    assert royal["writings"]
    assert star["writings"]
    assert royal["writings"][0]["impact"]["referenced_entities"]
    assert royal["writings"][0]["impact"]["relation_changes"]
    assert {writing["episode"] for writing in royal["writings"]} >= {1, 2}
    assert all("ontology_changes" in writing for writing in royal["writings"])
    assert any(change["change_type"] == "추가" for writing in royal["writings"] for change in writing["ontology_changes"])
    assert any(change["change_type"] == "수정" for writing in royal["writings"] for change in writing["ontology_changes"])
    assert "graph" in royal
    assert royal["graph"]["nodes"]
    assert royal["graph"]["edges"]
    assert royal["graph"]["timeline"]["chapters"]
    assert {node["type"] for node in royal["graph"]["nodes"]} >= {"character", "faction", "place", "knowledge"}
    assert any(node["id"] == "know_arin_poison" and node["span_label"] == "2장부터" for node in royal["graph"]["nodes"])
    assert any(edge["kind"] == "knowledge" and edge["span_label"] == "2장부터" for edge in royal["graph"]["edges"])
    assert {item["id"] for item in royal["graph"]["filters"]} >= {"character", "faction", "place", "knowledge"}
    assert all("x" in node and "y" in node and "degree" in node for node in royal["graph"]["nodes"])
    assert all("subject_id" in edge and "object_id" in edge and "span" in edge for edge in royal["graph"]["edges"])


def test_royal_demo_ontology_does_not_offer_existing_facts_as_pending_candidates() -> None:
    client = TestClient(create_app())

    royal = client.get("/api/workspaces/royal-mystery").json()
    existing_facts = {node["name"] for node in royal["graph"]["nodes"] if node["type"] == "knowledge"}
    existing_relations = {
        f"{edge['subject_name']} → {edge['predicate_label']} → {edge['object_name']}"
        for edge in royal["graph"]["edges"]
        if edge["kind"] == "relation"
    }
    pending_targets = {candidate["target_name"] for candidate in royal["ontology_candidates"] if candidate["status"] == "pending"}

    assert existing_facts.isdisjoint(pending_targets)
    assert existing_relations.isdisjoint(pending_targets)
    assert "시온의 죽음" not in {event["name"] for event in royal["events"]}


def test_graph_labels_are_layered_and_truncated_to_prevent_click_overlap() -> None:
    client = TestClient(create_app())

    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text

    assert "graph-node-title" in script
    assert "graph-node-meta" in script
    assert "formatGraphNodeName" in script
    assert "data-edge-label" in script
    assert "z-index: 6" in styles
    assert "-webkit-line-clamp: 2" in styles
    assert "max-width: 150px" in styles


def test_analyze_writing_text_reports_entity_relation_and_knowledge_changes() -> None:
    client = TestClient(create_app())

    response = client.post(
        "/api/workspaces/royal-mystery/analyze-text",
        json={
            "title": "북문 대면",
            "body": "아린은 북문에서 시온을 불신했다. 시온은 왕이 독살되었다는 사실을 알고 있었다.",
        },
    )

    assert response.status_code == 200
    impact = response.json()["impact"]
    assert {item["entity_id"] for item in impact["referenced_entities"]} >= {"char_arin", "char_sion", "place_gate"}
    assert any(change["predicate"] == "불신" for change in impact["relation_changes"])
    assert any("왕은 독살되었다" in change["fact"] for change in impact["knowledge_changes"])


def test_update_workspace_writing_saves_version_and_persists(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    client = TestClient(create_app())

    response = client.put(
        "/api/workspaces/royal-mystery/writings/episode_royal_02",
        json={
            "title": "2화 · 북문 아래의 재추궁",
            "body": "아린은 북문에서 시온을 다시 불신했다. 시온은 왕이 독살되었다는 사실을 끝내 인정했다.",
            "change_note": "시온의 인정 장면을 강화",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["writing"]["title"] == "2화 · 북문 아래의 재추궁"
    assert payload["writing"]["body"].startswith("아린은 북문에서 시온을 다시 불신했다")
    assert payload["writing"]["revision"] == 2
    assert payload["writing"]["versions"][0]["revision"] == 1
    assert payload["writing"]["versions"][0]["body"].startswith("아린은 북문에서 시온을 불신했다")
    assert payload["writing"]["versions"][0]["change_note"] == "시온의 인정 장면을 강화"
    assert payload["writing"]["impact"]["referenced_entities"]

    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    fresh_client = TestClient(create_app())
    fresh = fresh_client.get("/api/workspaces/royal-mystery").json()
    edited = next(item for item in fresh["writings"] if item["id"] == "episode_royal_02")
    assert edited["title"] == "2화 · 북문 아래의 재추궁"
    assert "끝내 인정했다" in edited["body"]
    assert edited["revision"] == 2
    assert edited["versions"][0]["revision"] == 1


def test_update_workspace_writing_requires_known_workspace_and_episode() -> None:
    client = TestClient(create_app())

    missing_workspace = client.put(
        "/api/workspaces/missing/writings/episode_royal_02",
        json={"title": "수정", "body": "본문"},
    )
    missing_episode = client.put(
        "/api/workspaces/royal-mystery/writings/missing",
        json={"title": "수정", "body": "본문"},
    )

    assert missing_workspace.status_code == 404
    assert missing_episode.status_code == 404


def test_ontology_candidate_approval_rejection_and_graph_diff_persist(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    client = TestClient(create_app())

    detail = client.get("/api/workspaces/royal-mystery").json()
    candidates = detail["ontology_candidates"]
    assert candidates
    candidate = next(item for item in candidates if item["status"] == "pending")
    assert "graph_diff" not in candidate

    approved = client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{candidate['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["candidate"]["status"] == "approved"
    approved_detail = client.get("/api/workspaces/royal-mystery").json()
    assert not any(item["id"] == candidate["id"] for item in approved_detail["ontology_candidates"])
    assert any(node.get("candidate_id") == candidate["id"] for node in approved_detail["graph"]["nodes"])

    reject_target = next(item for item in approved_detail["ontology_candidates"] if item["status"] == "pending" and item["id"] != candidate["id"])
    rejected = client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{reject_target['id']}/reject")
    assert rejected.status_code == 200
    assert rejected.json()["candidate"]["status"] == "rejected"

    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    fresh = TestClient(create_app()).get("/api/workspaces/royal-mystery").json()
    assert not any(item["id"] in {candidate["id"], reject_target["id"]} for item in fresh["ontology_candidates"])


def test_ontology_agent_chat_extracts_pending_candidates_from_agent_response_only(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None

    class FakeOntologyAgentService:
        def chat_about_ontology(self, request, *, context):
            assert context["ontology"]["entities"]
            assert context["ontology"]["relations"]
            assert context["writings"]
            assert request["prompt"].startswith("사용자 대화 원문")
            return {
                "model": "fake-model",
                "answer": "서기관은 발신자가 아니라 전달자입니다. 후보는 전달 관계와 지식 상태만 분리합니다.",
                "raw_text": "agent-json",
                "ontology_candidates": [
                    {
                        "change_type": "추가",
                        "target_type": "관계",
                        "target_name": "왕실 서기관 → 전달 → 아린",
                        "description": "서기관이 익명 편지를 아린에게 전달한 관계입니다.",
                    },
                    {
                        "change_type": "추가",
                        "target_type": "상태",
                        "target_name": "왕실 서기관의 발신자 지식: 모름",
                        "description": "서기관은 진짜 발신자를 모르는 상태입니다.",
                    },
                ],
            }

    client = TestClient(create_app(codex_service=FakeOntologyAgentService()))

    response = client.post(
        "/api/workspaces/royal-mystery/ontology-agent/chat",
        json={
            "prompt": "사용자 대화 원문을 후보로 만들지 말고 Agent 응답의 온톨로지 요소만 후보로 넣어줘",
            "conversation_history": [{"role": "assistant", "content": "이전에는 북문 밀사를 논의했습니다."}],
            "model": "fake-model",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "fake-model"
    assert payload["context"]["ontology"]["entities"]
    assert payload["context"]["ontology"]["relations"]
    assert payload["writings_context_delivered"] is True
    assert payload["conversation_history"]
    assert payload["extracted_candidates"]
    assert all(candidate["status"] == "pending" for candidate in payload["extracted_candidates"])
    assert {candidate["target_name"] for candidate in payload["extracted_candidates"]} == {
        "왕실 서기관 → 전달 → 아린",
        "왕실 서기관의 발신자 지식: 모름",
    }
    assert all(candidate["target_type"] != "메모" for candidate in payload["extracted_candidates"])
    assert not any("사용자 대화 원문" in candidate["target_name"] for candidate in payload["extracted_candidates"])

    detail = client.get("/api/workspaces/royal-mystery").json()
    pending_names = {candidate["target_name"] for candidate in detail["ontology_candidates"]}
    assert "왕실 서기관 → 전달 → 아린" in pending_names
    assert "왕실 서기관의 발신자 지식: 모름" in pending_names

    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES["royal-mystery"].append(
        {
            "id": "candidate_ontology_agent_chat_royal-mystery_bad_chat_text",
            "status": "pending",
            "change_type": "추가",
            "target_type": "메모",
            "target_name": "사용자 대화 원문을 잘못 후보화한 항목",
            "description": "이전 버그로 저장된 잘못된 Agent 대화 후보",
            "source": "ontology_agent_chat",
        }
    )
    detail = client.get("/api/workspaces/royal-mystery").json()
    assert not any(candidate["target_type"] == "메모" and candidate.get("source") == "ontology_agent_chat" for candidate in detail["ontology_candidates"])


def test_extract_ontology_from_writing_adds_agent_response_candidates_only(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None

    class FakeWritingOntologyService:
        def extract_ontology_from_writing(self, request, *, context):
            assert request["writing_id"] == "episode_royal_01"
            assert "서기관 원문 미끼" in request["instruction"]
            assert "서기관 원문 미끼" not in request["body"]
            assert context["ontology"]["entities"]
            assert context["manuscript"]["id"] == "episode_royal_01"
            return {
                "model": "fake-model",
                "answer": "1화 원고에서 전달자와 지식 상태를 분리했습니다.",
                "raw_text": "agent-json",
                "ontology_candidates": [
                    {
                        "change_type": "추가",
                        "target_type": "Relation",
                        "target_name": "왕실 서기관 → 전달한다 → 익명 편지",
                        "description": "왕실 서기관은 발신자가 아니라 아린에게 편지를 전달한 인물입니다.",
                    },
                    {
                        "change_type": "추가",
                        "target_type": "Knowledge",
                        "target_name": "왕실 서기관은 진짜 발신자를 모른다",
                        "description": "서기관은 편지의 실제 발신자를 알지 못합니다.",
                    },
                ],
                "conflicts": [
                    {"level": "검토", "summary": "기존 익명 편지 발신자 후보와 구분 필요"},
                ],
            }

    client = TestClient(create_app(codex_service=FakeWritingOntologyService()))
    response = client.post(
        "/api/workspaces/royal-mystery/writings/episode_royal_01/ontology-extract",
        json={"model": "fake-model", "instruction": "서기관 원문 미끼를 그대로 후보로 넣지 말고 회차 원고에서 온톨로지만 추출"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "fake-model"
    assert payload["writing_id"] == "episode_royal_01"
    assert payload["writing"]["body"].startswith("아린은 왕궁")
    assert payload["context"]["ontology"]["entities"]
    assert payload["workflow"] == ["회차 원고 읽기", "기존 설정과 비교", "응답 JSON에서 후보 분리", "승인 후 관계도 반영"]
    assert {candidate["target_name"] for candidate in payload["extracted_candidates"]} == {
        "왕실 서기관 → 전달한다 → 익명 편지",
        "왕실 서기관은 진짜 발신자를 모른다",
    }
    assert all(candidate["target_type"] in {"관계", "지식"} for candidate in payload["extracted_candidates"])
    assert not any("서기관 원문 미끼" in candidate["target_name"] for candidate in payload["extracted_candidates"])
    assert payload["conflicts"]

    detail = client.get("/api/workspaces/royal-mystery").json()
    pending_names = {candidate["target_name"] for candidate in detail["ontology_candidates"]}
    assert "왕실 서기관 → 전달한다 → 익명 편지" in pending_names
    assert "왕실 서기관은 진짜 발신자를 모른다" in pending_names


def test_extract_ontology_from_writing_requires_known_workspace_and_writing() -> None:
    client = TestClient(create_app())
    missing_workspace = client.post("/api/workspaces/missing/writings/episode_royal_01/ontology-extract", json={"instruction": "추출"})
    missing_writing = client.post("/api/workspaces/royal-mystery/writings/missing/ontology-extract", json={"instruction": "추출"})
    assert missing_workspace.status_code == 404
    assert missing_writing.status_code == 404


def test_writing_consistency_check_reports_scene_timeline_and_pending_ontology() -> None:
    client = TestClient(create_app())

    response = client.get("/api/workspaces/royal-mystery/writings/episode_royal_01/consistency-check")

    assert response.status_code == 200
    payload = response.json()
    assert payload["workspace_id"] == "royal-mystery"
    assert payload["writing_id"] == "episode_royal_01"
    assert payload["episode"] == 1
    assert payload["chapter"] == 4
    assert payload["verdict"]["label"] in {"점검 필요", "주의"}
    assert payload["metrics"]["referenced_entities"] >= 2
    assert payload["metrics"]["pending_candidates"] >= 2
    assert {item["type"] for item in payload["checks"]} >= {"scene_link", "pending_ontology", "ontology_impact"}
    assert any(item["status"] == "ok" and item["type"] == "scene_link" for item in payload["checks"])
    assert payload["writing"]["scene_id"] == "scene_trial"
    assert any("설정 변화 감지" in action for action in payload["next_actions"])
    assert all("graph_diff" not in candidate for candidate in payload["pending_candidates"])


def test_writing_consistency_check_requires_known_workspace_and_writing() -> None:
    client = TestClient(create_app())
    missing_workspace = client.get("/api/workspaces/missing/writings/episode_royal_01/consistency-check")
    missing_writing = client.get("/api/workspaces/royal-mystery/writings/missing/consistency-check")
    assert missing_workspace.status_code == 404
    assert missing_writing.status_code == 404


def test_ontology_candidate_action_requires_known_candidate() -> None:
    client = TestClient(create_app())
    missing_workspace = client.post("/api/workspaces/missing/ontology-candidates/candidate/approve")
    missing_candidate = client.post("/api/workspaces/royal-mystery/ontology-candidates/missing/approve")
    assert missing_workspace.status_code == 404
    assert missing_candidate.status_code == 404


def test_workspace_exposes_writer_facing_story_hooks_and_next_actions() -> None:
    client = TestClient(create_app())

    payload = client.get("/api/workspaces/royal-mystery").json()

    assert "story_hooks" in payload
    hooks = payload["story_hooks"]
    assert hooks
    assert {hook["status_label"] for hook in hooks} >= {"미회수", "진행 중"}
    assert any(hook["title"] == "익명 편지의 발신자" for hook in hooks)
    assert all("온톨로지" not in action for hook in hooks for action in hook["next_actions"])
    first = next(hook for hook in hooks if hook["id"] == "hook_royal_letter_sender")
    assert first["introduced_in"] == 1
    assert first["related_writings"]
    assert first["related_entities"]


def test_story_hook_status_update_persists_and_requires_known_hook(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES.clear()
    workspace_store._CUSTOM_STORY_HOOK_OVERRIDES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    client = TestClient(create_app())

    response = client.put(
        "/api/workspaces/royal-mystery/story-hooks/hook_royal_letter_sender",
        json={"status": "resolved", "note": "3화에서 발신자 단서를 회수"},
    )

    assert response.status_code == 200
    hook = response.json()["story_hook"]
    assert hook["status"] == "resolved"
    assert hook["status_label"] == "회수 완료"
    assert hook["note"] == "3화에서 발신자 단서를 회수"

    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES.clear()
    workspace_store._CUSTOM_STORY_HOOK_OVERRIDES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    fresh = TestClient(create_app()).get("/api/workspaces/royal-mystery").json()
    assert next(item for item in fresh["story_hooks"] if item["id"] == "hook_royal_letter_sender")["status_label"] == "회수 완료"

    missing = client.put("/api/workspaces/royal-mystery/story-hooks/missing", json={"status": "open"})
    bad_status = client.put("/api/workspaces/royal-mystery/story-hooks/hook_royal_letter_sender", json={"status": "invalid"})
    assert missing.status_code == 404
    assert bad_status.status_code == 404


def test_public_ui_uses_writer_terms_for_writing_board_and_hooks() -> None:
    client = TestClient(create_app())
    combined = client.get("/").text + client.get("/static/app.js").text

    assert "집필 작업실" in combined
    assert "떡밥 보드" not in combined
    assert "story-hooks-section" not in combined
    assert "story-hooks/" not in combined
    assert "미해결 설정 단서" in combined
    assert "설정 변화 감지" in combined
    assert "모순 검사" in combined
    assert "설정 업데이트 후보" in combined
    for technical_label in ["회차 온톨로지 추출", "회차 일관성 점검", "온톨로지 업데이트 후보", "언급 엔티티"]:
        assert technical_label not in combined


def test_mobile_writer_layout_prioritizes_manuscript_and_touch_navigation() -> None:
    client = TestClient(create_app())
    html = client.get("/").text
    styles = client.get("/static/styles.css").text

    assert 'name="viewport" content="width=device-width, initial-scale=1.0"' in html
    assert 'id="story-hooks-section"' not in html
    assert 'data-scroll-target="story-hooks-section"' not in html
    # One scrollable tab row on mobile instead of a second quick-nav row.
    assert 'class="mobile-quick-nav"' not in html
    assert 'class="main-tab-nav"' in html
    assert "@media (max-width: 760px)" in styles
    assert "100dvh" in styles
    assert ".explorer-writing-list" in styles
    assert "overflow-x: auto" in styles
    assert "scroll-snap-type: x proximity" in styles
    assert "position: sticky" in styles
    assert "env(safe-area-inset-bottom)" in styles


def test_current_writing_loop_rewrites_selected_episode_with_ontology_context_and_persists(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._LOADED_CUSTOM_PATH = None

    class FakeWritingAgent:
        def __init__(self) -> None:
            self.request = None
            self.context = None

        def generate_current_writing(self, request, *, context):
            self.request = request
            self.context = context
            return {
                "model": "fake-writer",
                "title": "2화 · 북문 아래의 추궁",
                "body": "아린은 북문 아래에서 시온의 침묵이 왕궁 독살 사건과 이어진다는 사실을 온톨로지 맥락 안에서 다시 추궁했다.",
                "ontology_changes": [
                    {"change_type": "수정", "target_type": "Relation", "target_name": "아린 → 불신 → 시온", "description": "현재 화에서 불신이 강화된다."}
                ],
            }

    fake_agent = FakeWritingAgent()
    client = TestClient(create_app(codex_service=fake_agent))

    response = client.post(
        "/api/workspaces/royal-mystery/writings/next-episode",
        json={
            "writing_id": "episode_royal_02",
            "episode_goal": "북부파 밀사를 추적하며 시온의 침묵 이유를 드러낸다",
            "tone": "궁정 미스터리 긴장감",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    draft = payload["writing"]
    assert draft["id"] == "episode_royal_02"
    assert draft["episode"] == 2
    assert draft["revision"] == 2
    assert "온톨로지 맥락" in draft["body"]
    assert "현재 화" in payload["loop_context"]["mode"]
    assert payload["loop_context"]["current_episode"] == 2
    assert fake_agent.request["writing_id"] == "episode_royal_02"
    assert fake_agent.context["ontology"]["entities"]
    assert fake_agent.context["manuscript"]["id"] == "episode_royal_02"
    assert fake_agent.context["manuscript"]["body"].startswith("아린은 북문")
    assert draft["ontology_changes"][0]["target_name"] == "아린 → 불신 → 시온"

    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    fresh = TestClient(create_app()).get("/api/workspaces/royal-mystery").json()
    persisted = [item for item in fresh["writings"] if item["id"] == "episode_royal_02"]
    assert len(persisted) == 1
    assert persisted[0]["episode"] == 2
    assert "온톨로지 맥락" in persisted[0]["body"]
    assert not any(item["episode"] == 3 and item["id"].startswith("episode_royal") for item in fresh["writings"])


def test_next_episode_requires_known_workspace() -> None:
    client = TestClient(create_app())
    response = client.post("/api/workspaces/missing/writings/next-episode", json={"episode_goal": "다음 사건"})
    assert response.status_code == 404


def _reset_store(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PLOTFORGE_CUSTOM_WORKSPACES_PATH", str(tmp_path / "custom_workspaces.json"))
    workspace_store._CUSTOM_WORKSPACES.clear()
    workspace_store._CUSTOM_WRITING_OVERRIDES.clear()
    workspace_store._CUSTOM_WRITING_ADDITIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None


class FakeReviser:
    def __init__(self) -> None:
        self.calls = 0
        self.context = None

    def revise_writing(self, request, *, context):
        self.calls += 1
        self.context = context
        return {
            "model": "fake-editor",
            "body": f"시온은 떨리는 손을 감췄다. ({request['instruction']})",
            "ontology_changes": [
                {"change_type": "추가", "target_type": "State", "target_name": "시온의 동요", "description": "시온의 감정 상태가 드러난다."}
            ],
        }


def test_writing_ai_editor_previews_with_ai_then_applies_the_previewed_body(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    reviser = FakeReviser()
    client = TestClient(create_app(codex_service=reviser))

    preview = client.post(
        "/api/workspaces/royal-mystery/writings/episode_royal_02/ai-edit",
        json={"instruction": "시온의 동요를 더 선명하게", "apply": False},
    )
    assert preview.status_code == 200
    payload = preview.json()
    assert payload["original_body"].startswith("아린은 북문")
    assert payload["revised_body"].startswith("시온은 떨리는 손을")
    assert "AI 수정 반영" not in payload["revised_body"]
    assert payload["agent_context"]["manuscript"]["body"].startswith("아린은 북문")
    assert payload["ontology_update_candidates"][0]["target_name"] == "시온의 동요"
    assert "writing" not in payload
    assert reviser.calls == 1

    applied = client.post(
        "/api/workspaces/royal-mystery/writings/episode_royal_02/ai-edit",
        json={
            "instruction": "시온의 동요를 더 선명하게",
            "apply": True,
            "base_revision": payload["base_revision"],
            "revised_body": payload["revised_body"],
            "ontology_update_candidates": payload["ontology_update_candidates"],
        },
    )
    assert applied.status_code == 200
    writing = applied.json()["writing"]
    assert reviser.calls == 1
    assert writing["body"] == payload["revised_body"]
    assert writing["revision"] == 2
    assert writing["versions"][0]["body"].startswith("아린은 북문")
    pending = client.get("/api/workspaces/royal-mystery").json()["ontology_candidates"]
    assert any(candidate["target_name"] == "시온의 동요" for candidate in pending)


def test_writing_ai_editor_reports_readable_error_when_ai_is_unavailable(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)

    class BrokenAgent:
        def revise_writing(self, request, *, context):
            raise RuntimeError("Hermes 로그인 정보를 찾지 못했습니다")

        def generate_current_writing(self, request, *, context):
            raise RuntimeError("Hermes 로그인 정보를 찾지 못했습니다")

    client = TestClient(create_app(codex_service=BrokenAgent()))
    edit = client.post(
        "/api/workspaces/royal-mystery/writings/episode_royal_02/ai-edit",
        json={"instruction": "긴장감 강화", "apply": True},
    )
    assert edit.status_code == 503
    assert "Hermes 로그인 정보를 찾지 못했습니다" in edit.json()["detail"]

    write = client.post("/api/workspaces/royal-mystery/writings/current-episode", json={"episode_goal": "추적"})
    assert write.status_code == 503
    assert write.json()["detail"].startswith("AI를 사용할 수 없어요")

    body = client.get("/api/workspaces/royal-mystery").json()["writings"]
    assert next(item for item in body if item["id"] == "episode_royal_02")["revision"] == 1


def test_create_writing_adds_next_episode_that_can_be_saved_and_persists(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    client = TestClient(create_app())

    created = client.post("/api/workspaces/royal-mystery/writings", json={"title": "밀사의 그림자"})
    assert created.status_code == 200
    writing = created.json()["writing"]
    assert writing["episode"] == 3
    assert writing["title"] == "3화 · 밀사의 그림자"
    assert writing["body"] == ""

    saved = client.put(
        f"/api/workspaces/royal-mystery/writings/{writing['id']}",
        json={"title": writing["title"], "body": "아린은 밀사의 발자국을 따라갔다."},
    )
    assert saved.status_code == 200
    assert saved.json()["writing"]["revision"] == 2

    _reset_store(tmp_path, monkeypatch)
    fresh = TestClient(create_app()).get("/api/workspaces/royal-mystery").json()["writings"]
    third = next(item for item in fresh if item["id"] == writing["id"])
    assert third["body"] == "아린은 밀사의 발자국을 따라갔다."
    assert [item["episode"] for item in fresh] == [1, 2, 3]

    assert client.post("/api/workspaces/missing/writings", json={}).status_code == 404


def test_paragraph_editor_requires_known_workspace_writing_and_paragraph() -> None:
    client = TestClient(create_app())
    missing_workspace = client.post("/api/workspaces/missing/writings/episode_royal_02/paragraph-edit", json={"paragraph_index": 0, "instruction": "수정"})
    missing_writing = client.post("/api/workspaces/royal-mystery/writings/missing/paragraph-edit", json={"paragraph_index": 0, "instruction": "수정"})
    missing_paragraph = client.post("/api/workspaces/royal-mystery/writings/episode_royal_02/paragraph-edit", json={"paragraph_index": 99, "instruction": "수정"})
    assert missing_workspace.status_code == 404
    assert missing_writing.status_code == 404
    assert missing_paragraph.status_code == 404


def test_public_ui_text_is_korean_first_without_old_english_labels() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text
    combined = html + "\n" + script

    assert "장편 집필·설정 관리 작업실" in combined
    assert "워크스페이스" in combined
    assert "인물" in combined
    assert "집필물" in combined
    assert "화별 원고" in combined
    assert "화별 원고 목록" in combined
    assert "화 선택" not in combined
    assert "회차 선택" not in combined
    assert "선택 회차" not in combined
    assert "설정 관계 한눈에" in html
    assert "관계와 소속" in combined
    assert "사건과 장면 연결" in combined
    assert "설정 목록" in combined
    assert "지식과 비밀" in combined
    assert "누구와 누구" in combined
    assert "누가 어디 소속" in combined
    assert "관계 돋보기" in combined
    assert "중심 설정" in combined
    assert "주변 관계" in combined
    assert "setting-focus-lens" in script
    assert "setting-focus-chip" in script
    assert "setting-lens-spoke" in script
    assert "data-setting-focus-id" in script
    assert "그래프 캔버스" not in html
    assert "노드 상세" not in html
    assert "그래프 필터" not in html
    assert html.index('id="setting-map-section"') < html.index('id="ontology-agent-section"')
    assert "변화 분석" in combined
    assert "시장 조사 기반 집필 시퀀스" in combined
    assert "새 워크스페이스 만들기" in combined
    assert "AI 세계관 설계" in combined
    assert "AI 피드백/Q&A" in combined
    assert "이전 생성 결과와 현재 워크스페이스를 기반으로 질문하거나 내용 추가를 요청합니다." in combined
    assert "설계안 적용" in combined
    assert "장르/독자 약속 → 세계 규칙 → 인물·세력·장소 → 초기 설정집 → 오프닝 후킹" in combined
    assert "시장 조사 → 집필 전략 → 설정 기반 집필 → 편집/업데이트" in combined
    assert 'id="entities"' not in html
    assert 'id="relations"' not in html
    assert 'id="knowledge"' not in html
    assert "episode-tabs" not in script
    assert "selectedWritingId" in script
    assert "syncGraphToWriting" in script
    assert "/api/ai/workspaces/chat" in script
    assert "lastAiArtifact" in script
    assert "/api/workspaces/${encodeURIComponent(activeWorkspaceId)}/writings/${encodeURIComponent(writingId)}" in script
    assert "원고 저장" in combined
    assert "버전 기록" in combined

    assert "설정 업데이트 후보" in combined
    assert "승인" in combined
    assert "반려" in combined
    assert "그래프 diff" not in combined
    assert "현재 화 작성" in combined
    assert "현재 화 원고" in combined
    assert "미해결 설정 단서" in combined
    assert "현재 설정 상태" in combined
    assert "이번 화 목표" in combined
    assert "현재 화 이어쓰기" in combined
    assert "다음 화 작성" not in combined
    assert "다음 화 초안 생성" not in combined
    assert "streamAgentProgress" in script
    assert "typewriterText" in script
    assert "streaming-text" in combined
    assert "agent-progress-card" in combined
    assert "설정 추가 AI Agent" in combined
    assert "전체 설정과 대화 기록을 함께 전달" in combined
    assert "AI 수정" in combined
    assert "선택 문단 AI 수정" not in combined
    assert "문단 번호" not in combined
    assert "설정 변화 감지" in combined
    assert "추출된 회차 후보" in combined
    assert "충돌/확인 필요" in combined
    assert "모순 검사" in combined
    assert "모순 검사 실행" in combined
    assert "renderWritingConsistencyResult" in script
    assert "handleWritingConsistencyCheck" in script
    assert "/consistency-check" in script
    assert "충돌 검사" in combined
    assert "적용" in combined
    assert "취소" in combined
    assert "handleParagraphEdit" in script
    assert "handleWritingOntologyExtract" in script
    assert "/ontology-extract" in script
    assert "/ai-edit" in script
    assert "/ontology-agent/chat" in script
    assert "ontology-agent-model-buttons" in html
    assert 'id="ontology-agent-button" type="submit"' in html
    assert "renderOntologyAgentModelChoices" in script
    assert "data-ontology-agent-model" in script
    assert "requestSubmit()" in script
    assert "visually-hidden-select" in styles
    assert "model-choice.active" in styles
    assert "#writings-section .writing-fill-stage textarea[id^=\"writing-body-\"]" in styles
    assert "overflow-wrap: anywhere" in styles
    assert "word-break: break-word" in styles
    assert "line-break: anywhere" in styles
    assert ".writing-fill-stage .writing-editor-card { display: grid; grid-template-rows: auto minmax(0, 1fr) auto auto; overflow: hidden; }" in styles
    assert "renderNextEpisodeLoop" in script
    assert "/writings/current-episode" in script
    assert "/writings/next-episode" not in script
    assert "renderOntologyCandidates" in script
    assert "/ontology-candidates/${encodeURIComponent(candidateId)}" in script
    assert "{ status }, 'PUT'" in script
    assert "팔란티어식 링크 분석" not in combined
    forbidden_ui_fragments = [
        "Story Ontology Workspace",
        "Workspace Summary",
        "Entities",
        "Scenes",
        "Timeline Relations",
        "Validation issues",
        "Planner",
        "Writer",
        "Critic",
        "Genre:",
        "Focus:",
        "Desire:",
        "Visibility:",
        "Span:",
        "SF",
    ]
    for fragment in forbidden_ui_fragments:
        assert fragment not in combined

def test_mobile_ui_has_sticky_quick_navigation_and_touch_safe_layout() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text

    assert 'data-open-workspace-create' in html
    assert '@media (max-width: 640px)' in styles
    assert '@media (max-width: 760px)' in styles
    assert 'position: sticky' in styles
    assert 'top: 0' in styles
    assert 'scroll-snap-type: x proximity' in styles
    assert 'min-height: 44px' in styles
    assert 'safe-area-inset-bottom' in styles
    assert 'overflow-x: auto' in styles
    assert 'renderSettingMap' in script
    assert 'setting-overview-flow' in script
    assert 'setting-relationship-row' in script
    assert 'setting-event-row' in script
    assert 'setting-focus-lens' in script
    assert 'setting-lens-map' in styles
    assert 'setting-lens-spoke' in styles
    assert 'setting-map-grid' not in script
    assert 'setting-map-grid' not in styles
    assert 'setting-map-column' not in styles
    assert 'setting-entity-list { display: grid; grid-template-columns' not in styles
    assert '.setting-map-panel {\n  overflow: visible;' in styles
    assert 'setting-relation-card' in script
    assert 'setting-knowledge-card' in script
    assert 'graph-canvas-scroll' not in html
    assert 'min-width: 680px' not in styles


def test_writer_ide_shell_frames_the_app_like_a_focused_writing_editor() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text
    combined = html + "\n" + script + "\n" + styles

    assert 'class="plotforge-ide-shell"' in html
    assert 'class="ide-activity-bar"' in html
    assert 'class="ide-explorer"' in html
    assert 'class="ide-editor-stage"' in html
    assert 'class="ide-assistant-rail"' in html
    assert 'class="ide-status-bar"' not in html
    assert 'id="topbar-workspace-name"' in html
    assert "renderTopbarWorkspace" in script
    assert "원고 탐색기" in combined
    assert "화별 원고 목록" in combined
    assert 'id="explorer-writing-list"' in html
    assert 'data-resize-handle="explorer"' in html
    assert 'data-resize-handle="assistant"' in html
    assert "작가 보조 패널" in combined
    assert "오늘의 작업 큐" not in combined
    assert "Codex 연결 상태" not in combined
    assert "집필에 집중" not in combined
    assert "Focus" not in combined
    assert "AI 집필 탭에서 실시간 연결 상태" not in combined
    assert "main-tab-nav" in combined
    assert "--explorer-width" in styles
    assert "--assistant-width" in styles
    assert "minmax(0, 1fr)" in styles
    assert "height: 100vh" in styles
    assert "position: sticky" in styles
    assert "window.activePlotForgeTab || 'writing'" in script
    assert "window-dots" not in combined


def test_writer_ide_activity_bar_and_episode_list_are_real_navigation() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    combined = html + "\n" + script

    assert 'data-activity-target="writing"' in html
    assert 'data-activity-target="ontology"' in html
    assert 'data-activity-target="analysis"' in html
    assert "initializeActivityBar" in script
    assert "renderExplorerWritingList" in script
    assert "data-explorer-writing-id" in script
    assert "explorer-writing-file" in script
    assert "formatWritingFileName" in script
    assert "selectWriting(button.dataset.explorerWritingId)" in script
    assert "data-new-writing" in script
    assert "activateMainTab(button.dataset.activityTarget" in script
    assert "원고 열기" not in combined
    assert "writing.summary" not in script
    assert "의미없는 장식" not in combined


def test_writing_workspace_uses_left_explorer_instead_of_center_episode_picker() -> None:
    client = TestClient(create_app())

    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text
    combined = script + "\n" + styles

    assert "renderWritings" in script
    assert "renderEpisodeCard(selected)" in script
    assert "episode-tabs" not in combined
    assert "episode-tab-row" not in combined
    assert "data-writing-id" not in script
    assert "aria-label=\"화 선택\"" not in script
    assert '<div class="control-title">화 선택</div>' not in script


def test_writing_editor_keeps_support_panels_on_right_assistant_rail() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    combined = html + "\n" + script

    assert 'id="writing-assistant-tools"' in html
    assert 'id="assistant-scenes"' in html
    assert 'id="assistant-issues"' in html
    assert "renderWritingAssistant(selected)" in script
    assert "renderEpisodeSupportCard" in script
    assert "bindWritingActionHandlers" in script
    assert "episode-ontology" not in script
    assert "renderEpisodeSupportCard(selected)" not in script.split("function renderEpisodeCard", 1)[1].split("function renderWritingAssistant", 1)[0]
    assert "data-consistency-check-id" not in script.split("function renderEpisodeCard", 1)[1].split("function renderWritingAssistant", 1)[0]
    assert "data-ontology-extract-id" not in script.split("function renderEpisodeCard", 1)[1].split("function renderWritingAssistant", 1)[0]
    assert 'id="scenes"' not in html.split('<section id="writings-section"', 1)[1].split('<aside class="ide-assistant-rail"', 1)[0]
    assert 'id="issues"' not in html.split('<section id="writings-section"', 1)[1].split('<aside class="ide-assistant-rail"', 1)[0]
    assert "중앙 원고에는 제목·본문·저장만 남기고" not in combined
    assert "원고를 선택하면 이 화의 장면" not in combined


def test_dense_support_panels_are_collapsible_and_scroll_bounded() -> None:
    client = TestClient(create_app())

    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text

    assistant_block = script.split("function renderEpisodeSupportCard", 1)[1].split("function renderWritingAssistant", 1)[0]

    assert "assistant-tool-details" in assistant_block
    assert '<summary>AI 수정</summary>' in assistant_block
    assert '<summary>모순 검사</summary>' in assistant_block
    assert '<summary>설정 변화 감지</summary>' in assistant_block
    assert '<summary>설정 하이라이트 미리보기</summary>' in assistant_block
    assert '<summary>이 화의 설정 변화</summary>' in assistant_block
    assert ".assistant-tool-details:not([open])" in styles
    assert ".compact-assistant-stack { max-height: 280px; overflow: auto; }" in styles
    assert ".assistant-tool-card .manuscript { max-height: 180px; overflow: auto; }" in styles
    assert ".assistant-tool-card .change-list" in styles


def test_workspace_create_layout_stacks_brief_and_result_vertically() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    styles = client.get("/static/styles.css").text

    assert 'class="generator-grid workspace-create-grid"' in html
    assert ".workspace-create-grid { grid-template-columns: 1fr; }" in styles
    assert "grid-template-columns: minmax(320px, 460px) 1fr" not in styles
    assert ".workspace-create-grid .generator-form { max-width: none; }" in styles
    assert ".workspace-create-grid #workspace-design-result { max-height: min(72vh, 860px); }" in styles


def test_long_result_sections_are_scroll_bounded_instead_of_stretching_panels() -> None:
    client = TestClient(create_app())

    styles = client.get("/static/styles.css").text

    assert ".stack { display: grid; gap: 12px; align-items: start; align-content: start; }" in styles
    for selector in [
        "#workspace-design-result",
        "#workspace-chat-result",
        "#ontology-agent-result",
        "#generator-result",
        "#workflow-result",
        "#market-workflow-result",
        "#next-episode-loop",
        "#analysis-result",
    ]:
        assert selector in styles
    assert "max-height: min(58vh, 640px)" in styles
    assert "#ontology-candidates" in styles
    assert "max-height: min(62vh, 720px)" in styles
    assert ".setting-map-panel" in styles
    assert ".setting-map-board" in styles
    assert "#setting-map" in styles
    assert ".next-episode-grid .next-context-card p," in styles
    assert "max-height: 120px; overflow: auto" in styles


def test_center_writing_stage_is_only_the_manuscript_editor() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text
    writing_section = html.split('<section id="writings-section"', 1)[1].split('<section id="next-episode-section"', 1)[0]
    render_writings = script.split("function renderWritings", 1)[1].split("function bindWritingActionHandlers", 1)[0]

    assert "화별 원고" not in writing_section
    assert "연재 단위는 1화·2화처럼" not in writing_section
    assert "작품 시간축은 1장·2장처럼" not in writing_section
    assert "selected-episode-label" not in render_writings
    assert "formatWritingFileName(selected)" not in render_writings
    assert "writing-focus-stage" in html
    assert "writing-fill-stage" in render_writings
    episode_card = script.split("function renderEpisodeCard", 1)[1].split("function renderWritingAssistant", 1)[0]
    assert "writing-only-header" not in episode_card
    assert "최신 저장본" not in episode_card
    assert "저장하면 이전 본문" not in episode_card
    assert 'visually-hidden">화 제목' in episode_card
    assert 'visually-hidden">원고 편집' in episode_card
    assert 'visually-hidden">저장 메모' in episode_card
    assert "max-width: none" in styles

    assert "writing-fill-stage" in script
    assert "height: 100%" in styles
    assert "min-height: 0" in styles


def test_main_dashboard_uses_tabs_to_hide_inactive_sections() -> None:
    client = TestClient(create_app())

    html = client.get("/").text
    script = client.get("/static/app.js").text
    styles = client.get("/static/styles.css").text
    combined = html + "\n" + script + "\n" + styles

    assert 'class="main-tab-nav"' in html
    assert 'data-tab-target="workspace"' in html
    assert 'data-tab-target="create"' not in html
    assert 'data-open-workspace-create' in html
    assert 'data-tab-target="ontology"' in html
    assert 'data-tab-target="writing"' in html
    assert 'data-tab-target="ai"' in html
    assert 'data-tab-target="analysis"' in html
    assert 'data-tab-panel="workspace"' in html
    assert 'data-tab-panel="create"' not in html
    assert 'data-tab-panel="ontology"' in html
    assert 'data-tab-panel="writing"' in html
    assert 'data-tab-panel="ai"' in html
    assert 'data-tab-panel="analysis"' in html
    assert 'activateMainTab' in script
    assert "[data-tab-panel]" in script
    assert ".tab-panel.is-hidden" in styles
    assert "display: none" in styles
    assert "toggleWorkspaceCreate" in script
    assert "선택한 탭만 표시" not in combined


def test_approved_candidates_are_listed_and_sent_to_ai_as_confirmed_settings(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    reviser = FakeReviser()
    client = TestClient(create_app(codex_service=reviser))
    detail = client.get("/api/workspaces/royal-mystery").json()
    assert detail["approved_updates"] == []
    candidate = detail["ontology_candidates"][0]

    assert client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{candidate['id']}/approve").status_code == 200

    approved = client.get("/api/workspaces/royal-mystery").json()["approved_updates"]
    assert [item["id"] for item in approved] == [candidate["id"]]
    client.post("/api/workspaces/royal-mystery/writings/episode_royal_02/ai-edit", json={"instruction": "긴장감"})
    assert reviser.context["approved_updates"][0]["target_name"] == candidate["target_name"]


def test_ai_scene_generation_uses_the_selected_workspace() -> None:
    class RecordingAgent:
        def generate(self, request, *, workspace):
            from plotforge.codex import CodexGenerationResult, GeneratedScene

            return CodexGenerationResult(
                mode="scene",
                model="fake",
                raw_text=workspace.project.name,
                scene=GeneratedScene(title="t", summary="s", draft="d", continuity_notes=[], suggested_revealed_facts=[]),
            )

    client = TestClient(create_app(codex_service=RecordingAgent()))
    response = client.post(
        "/api/ai/generate",
        json={"workspace_id": "star-archive", "mode": "scene", "prompt": "장면", "chapter": 2, "pov_character_id": "char_rin"},
    )
    assert response.status_code == 200
    assert response.json()["raw_text"] == client.get("/api/workspaces/star-archive").json()["project"]["name"]
    missing = client.post("/api/ai/generate", json={"workspace_id": "missing", "mode": "scene", "prompt": "p", "chapter": 1, "pov_character_id": "x"})
    assert missing.status_code == 404


def test_scene_generation_prompt_includes_approved_settings(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)

    class RecordingAgent:
        workspace = None

        def generate(self, request, *, workspace):
            from plotforge.codex import CodexGenerationResult, GeneratedScene

            RecordingAgent.workspace = workspace
            return CodexGenerationResult(
                mode="scene",
                model="fake",
                raw_text="",
                scene=GeneratedScene(title="t", summary="s", draft="d", continuity_notes=[], suggested_revealed_facts=[]),
            )

    client = TestClient(create_app(codex_service=RecordingAgent()))
    candidate = client.get("/api/workspaces/royal-mystery").json()["ontology_candidates"][0]
    client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{candidate['id']}/approve")
    client.post("/api/ai/generate", json={"workspace_id": "royal-mystery", "mode": "scene", "prompt": "p", "chapter": 4, "pov_character_id": "char_arin"})

    assert any(
        candidate["target_name"] in note and candidate["change_type"] in note
        for note in RecordingAgent.workspace.approved_notes
    )
    from plotforge.codex import CodexGenerateRequest, PlotForgeCodexService

    prompt = PlotForgeCodexService()._build_user_prompt(
        CodexGenerateRequest(mode="scene", prompt="p", chapter=4, pov_character_id="char_arin"),
        RecordingAgent.workspace,
    )
    assert "작가가 승인한 설정 업데이트" in prompt
    assert candidate["target_name"] in prompt


def test_applying_a_stale_ai_preview_is_rejected(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    client = TestClient(create_app(codex_service=FakeReviser()))
    url = "/api/workspaces/royal-mystery/writings/episode_royal_02"
    preview = client.post(f"{url}/ai-edit", json={"instruction": "긴장감"}).json()
    assert preview["base_revision"] == 1
    client.put(url, json={"title": "2화 · 북문 아래의 추궁", "body": "다른 곳에서 고친 원고"})

    stale = client.post(
        f"{url}/ai-edit",
        json={"instruction": "긴장감", "apply": True, "base_revision": preview["base_revision"], "revised_body": preview["revised_body"]},
    )
    assert stale.status_code == 409
    missing_revision = client.post(
        f"{url}/ai-edit",
        json={"instruction": "긴장감", "apply": True, "revised_body": preview["revised_body"]},
    )
    assert missing_revision.status_code == 422
    current = next(item for item in client.get("/api/workspaces/royal-mystery").json()["writings"] if item["id"] == "episode_royal_02")
    assert current["body"] == "다른 곳에서 고친 원고"


def test_rewriting_an_episode_does_not_pass_old_approvals_to_new_changes(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)

    class Writer:
        def generate_current_writing(self, request, *, context):
            return {
                "title": "2화 · 북문 아래의 추궁",
                "body": "새 원고",
                "ontology_changes": [
                    {"change_type": "추가", "target_type": "사건", "target_name": "검토 안 한 새 사건", "description": "새 후보"},
                ],
            }

    client = TestClient(create_app(codex_service=Writer()))
    approved_id = "candidate_episode_royal_02_1"
    approved_name = next(c for c in client.get("/api/workspaces/royal-mystery").json()["ontology_candidates"] if c["id"] == approved_id)["target_name"]
    assert client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{approved_id}/approve").status_code == 200

    assert client.post(
        "/api/workspaces/royal-mystery/writings/current-episode",
        json={"writing_id": "episode_royal_02", "episode_goal": "추적"},
    ).status_code == 200

    detail = client.get("/api/workspaces/royal-mystery").json()
    approved_names = [item["target_name"] for item in detail["approved_updates"]]
    assert approved_name in approved_names
    assert "검토 안 한 새 사건" not in approved_names
    assert any(item["target_name"] == "검토 안 한 새 사건" for item in detail["ontology_candidates"])

    # Un-approving the archived approval must survive a reload from disk.
    archived_id = next(item["id"] for item in detail["approved_updates"] if item["target_name"] == approved_name)
    assert client.put(f"/api/workspaces/royal-mystery/ontology-candidates/{archived_id}", json={"status": "pending"}).status_code == 200
    workspace_store._CUSTOM_ONTOLOGY_DECISIONS.clear()
    workspace_store._CUSTOM_ONTOLOGY_CANDIDATES.clear()
    workspace_store._LOADED_CUSTOM_PATH = None
    reloaded = client.get("/api/workspaces/royal-mystery").json()
    assert approved_name not in [item["target_name"] for item in reloaded["approved_updates"]]
    assert archived_id in {item["id"] for item in reloaded["ontology_candidates"]}

    # ...and a later rewrite of the same episode must not bring it back.
    assert client.post(
        "/api/workspaces/royal-mystery/writings/current-episode",
        json={"writing_id": "episode_royal_02", "episode_goal": "다시 추적"},
    ).status_code == 200
    rewritten = client.get("/api/workspaces/royal-mystery").json()
    assert approved_name not in [item["target_name"] for item in rewritten["approved_updates"]]


def test_successive_rewrites_keep_each_approved_version_of_a_target(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    descriptions = iter(["첫 승인 설명", "두 번째 승인 설명", "세 번째"])

    class Writer:
        def generate_current_writing(self, request, *, context):
            return {
                "title": "2화 · 북문 아래의 추궁",
                "body": "새 원고",
                "ontology_changes": [{"change_type": "추가", "target_type": "사건", "target_name": "밀사 추적", "description": next(descriptions)}],
            }

    client = TestClient(create_app(codex_service=Writer()))
    rewrite = {"writing_id": "episode_royal_02", "episode_goal": "추적"}
    candidate_id = "candidate_episode_royal_02_1"
    for _ in range(2):
        assert client.post("/api/workspaces/royal-mystery/writings/current-episode", json=rewrite).status_code == 200
        assert client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{candidate_id}/approve").status_code == 200
    assert client.post("/api/workspaces/royal-mystery/writings/current-episode", json=rewrite).status_code == 200

    approved = [item["description"] for item in client.get("/api/workspaces/royal-mystery").json()["approved_updates"] if item["target_name"] == "밀사 추적"]
    assert "첫 승인 설명" in approved
    assert "두 번째 승인 설명" in approved


def test_repeated_agent_candidates_for_same_target_get_distinct_ids(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    descriptions = iter(["처음 설명", "바뀐 설명"])

    class Agent:
        def chat_about_ontology(self, request, *, context):
            return {"answer": "후보", "ontology_candidates": [{"target_type": "Entity", "target_name": "왕실 서기관", "description": next(descriptions)}]}

    client = TestClient(create_app(codex_service=Agent()))
    url = "/api/workspaces/royal-mystery/ontology-agent/chat"
    first = client.post(url, json={"prompt": "추가"}).json()["extracted_candidates"][0]
    assert client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{first['id']}/approve").status_code == 200
    second = client.post(url, json={"prompt": "수정"}).json()["extracted_candidates"][0]

    assert second["id"] != first["id"]
    pending = client.get("/api/workspaces/royal-mystery").json()["ontology_candidates"]
    assert any(item["id"] == second["id"] and item["description"] == "바뀐 설명" for item in pending)


def test_ai_apply_does_not_overwrite_a_save_made_during_generation(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    from plotforge.workspaces import UpdateWritingRequest, update_writing

    class SlowReviser:
        def revise_writing(self, request, *, context):
            update_writing(
                "royal-mystery",
                "episode_royal_02",
                UpdateWritingRequest(title="2화 · 북문 아래의 추궁", body="생성 중에 다른 곳에서 고친 원고"),
            )
            return {"body": "오래된 원고 기반 AI 수정본", "ontology_changes": []}

    client = TestClient(create_app(codex_service=SlowReviser()))
    response = client.post(
        "/api/workspaces/royal-mystery/writings/episode_royal_02/ai-edit",
        json={"instruction": "긴장감", "apply": True},
    )
    assert response.status_code == 409
    current = next(item for item in client.get("/api/workspaces/royal-mystery").json()["writings"] if item["id"] == "episode_royal_02")
    assert current["body"] == "생성 중에 다른 곳에서 고친 원고"


def test_approved_candidate_can_be_reopened_and_leaves_ai_context(tmp_path, monkeypatch) -> None:
    _reset_store(tmp_path, monkeypatch)
    client = TestClient(create_app())
    candidate = client.get("/api/workspaces/royal-mystery").json()["ontology_candidates"][0]
    client.post(f"/api/workspaces/royal-mystery/ontology-candidates/{candidate['id']}/approve")
    assert [item["id"] for item in client.get("/api/workspaces/royal-mystery").json()["approved_updates"]] == [candidate["id"]]

    reopened = client.put(f"/api/workspaces/royal-mystery/ontology-candidates/{candidate['id']}", json={"status": "pending"})
    assert reopened.status_code == 200
    assert reopened.json()["candidate"]["status"] == "pending"
    detail = client.get("/api/workspaces/royal-mystery").json()
    assert detail["approved_updates"] == []
    assert candidate["id"] in {item["id"] for item in detail["ontology_candidates"]}
    from plotforge.workspaces import workspace_for_ai

    assert workspace_for_ai("royal-mystery").approved_notes == []
