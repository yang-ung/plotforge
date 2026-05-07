from __future__ import annotations

from plotforge.ontology import StoryWorkspace, build_demo_workspace



def test_demo_workspace_tracks_relations_knowledge_and_scene_issues() -> None:
    workspace = build_demo_workspace()

    active_relation_ids = [relation.id for relation in workspace.active_relations_for("char_arin", chapter=4)]
    known_facts = [fact.fact for fact in workspace.knowledge_for("char_arin", chapter=4)]
    issues = workspace.validate_scene("scene_gate")

    assert active_relation_ids == ["rel_arin_member", "rel_arin_sion"]
    assert known_facts == ["왕은 독살되었다"]
    assert {issue["code"] for issue in issues} == {"pov_knowledge_leak"}
    assert {event.name for event in workspace.events.values()} == {"왕의 독살 사건"}


def test_workspace_json_roundtrip_preserves_scene_ids() -> None:
    workspace = build_demo_workspace()

    restored = StoryWorkspace.model_validate_json(workspace.model_dump_json())

    assert sorted(restored.scenes) == ["scene_gate", "scene_trial"]
