from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, Field

from plotforge.ontology import (
    Character,
    Event,
    Faction,
    KnowledgeFact,
    Place,
    Relation,
    Scene,
    StoryProject,
    StoryWorkspace,
    TimelineSpan,
    build_demo_workspace,
)


class WritingTextRequest(BaseModel):
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    scene_id: str | None = None


@dataclass(frozen=True)
class WorkspaceBundle:
    id: str
    workspace: StoryWorkspace
    writings: list[dict[str, Any]]


PREDICATE_KOREAN = {
    "member_of": "소속",
    "distrusts": "불신",
    "protects": "보호",
    "investigates": "조사",
    "opposes": "대립",
    "knows": "인지",
    "allied_with": "동맹",
    "controls": "통제",
    "trusts": "신뢰",
}

ENTITY_TYPE_KOREAN = {
    "character": "인물",
    "faction": "세력",
    "place": "장소",
}

VISIBILITY_KOREAN = {
    "public": "공개",
    "private": "비공개",
    "secret": "비밀",
}

ISSUE_KOREAN = {
    "dead_participant": "사망 인물 등장",
    "pov_knowledge_leak": "시점 지식 누수",
}


def build_workspace_registry() -> dict[str, WorkspaceBundle]:
    royal = build_demo_workspace()
    royal.project = StoryProject(
        name="왕궁 독살 미스터리",
        premise="왕의 독살과 금지된 혈통을 둘러싼 궁정 미스터리",
        genre="판타지 미스터리",
        focus="관계·지식·장면 검증 기반 집필",
    )
    star = _build_star_archive_workspace()
    return {
        "royal-mystery": WorkspaceBundle(
            id="royal-mystery",
            workspace=royal,
            writings=[
                {
                    "id": "episode_royal_01",
                    "episode": 1,
                    "title": "1화 · 독이 든 축배",
                    "scene_id": "scene_interrogation",
                    "chapter": 4,
                    "body": "아린은 왕궁의 연회장에서 왕이 독살되었다는 익명 편지를 받았다. 북부파 소속인 아린은 침묵했고, 시온은 아린에게 왕궁 밖으로 나가지 말라고 경고했다.",
                    "ontology_changes": [
                        {"change_type": "추가", "target_type": "지식", "target_name": "왕은 독살되었다", "description": "아린이 익명 편지를 통해 독살 가능성을 처음 인지한다."},
                        {"change_type": "추가", "target_type": "관계", "target_name": "아린 → 소속 → 북부파", "description": "아린의 정치적 배경이 독자에게 공개된다."},
                    ],
                },
                {
                    "id": "episode_royal_02",
                    "episode": 2,
                    "title": "2화 · 북문 아래의 추궁",
                    "scene_id": "scene_gate",
                    "chapter": 7,
                    "body": "아린은 북문에서 시온을 불신했다. 시온은 왕이 독살되었다는 사실을 알고 있었지만 침묵했다. 북부파의 밀사가 성문 밖으로 사라졌다.",
                    "ontology_changes": [
                        {"change_type": "수정", "target_type": "관계", "target_name": "아린 → 불신 → 시온", "description": "의심이 명시적 불신으로 강화된다."},
                        {"change_type": "추가", "target_type": "사건", "target_name": "북문 도주 단서", "description": "북부파 밀사가 다음 추적 장면의 원인이 된다."},
                    ],
                },
            ],
        ),
        "star-archive": WorkspaceBundle(
            id="star-archive",
            workspace=star,
            writings=[
                {
                    "id": "episode_star_01",
                    "episode": 1,
                    "title": "1화 · 사라진 별빛",
                    "scene_id": "scene_signal",
                    "chapter": 2,
                    "body": "린은 관측실에서 노아를 의심했다. 오르트 의회가 항성 기록을 삭제했다는 사실이 드러났다. 기록 보관소는 아직 열려 있었지만 접근 로그가 사라졌다.",
                    "ontology_changes": [
                        {"change_type": "추가", "target_type": "지식", "target_name": "항성 기록이 삭제되었다", "description": "린이 삭제된 항성 기록의 존재를 확인한다."},
                        {"change_type": "수정", "target_type": "관계", "target_name": "린 → 조사 → 기록 보관소", "description": "조사 목표가 추측에서 직접 복원으로 구체화된다."},
                    ],
                },
                {
                    "id": "episode_star_02",
                    "episode": 2,
                    "title": "2화 · 봉쇄 명령",
                    "scene_id": "scene_archive_lock",
                    "chapter": 3,
                    "body": "기록 보관소가 봉쇄되자 린은 노아의 보호가 감시인지 의심했다. 오르트 의회가 기록을 조작했다는 비밀 명령의 흔적이 남았다.",
                    "ontology_changes": [
                        {"change_type": "추가", "target_type": "사건", "target_name": "기록 보관소 봉쇄", "description": "보관소 접근 상태가 열림에서 봉쇄로 바뀐다."},
                        {"change_type": "삭제", "target_type": "상태", "target_name": "보관소 자유 접근", "description": "기존 조사 경로가 사라지고 우회 접근이 필요해진다."},
                    ],
                },
            ],
        ),
    }


def list_workspaces() -> list[dict[str, Any]]:
    return [
        {
            "id": bundle.id,
            "name": bundle.workspace.project.name,
            "premise": bundle.workspace.project.premise,
            "summary": bundle.workspace.summary(),
        }
        for bundle in build_workspace_registry().values()
    ]


def workspace_payload(workspace_id: str) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    workspace = bundle.workspace
    writings = [_writing_payload(writing, workspace) for writing in bundle.writings]
    return {
        "id": workspace_id,
        "project": workspace.project.model_dump(),
        "summary": workspace.summary(),
        "entities": [_entity_payload(entity) for entity in workspace.entities.values()],
        "relations": [_relation_payload(relation, workspace) for relation in workspace.relations.values()],
        "knowledge_facts": [_knowledge_payload(fact, workspace) for fact in workspace.knowledge_facts.values()],
        "events": [_event_payload(event, workspace) for event in workspace.events.values()],
        "scenes": [_scene_payload(scene, workspace) for scene in workspace.scenes.values()],
        "scene_validation_issues": [_issue_payload(issue, workspace) for issue in workspace.all_scene_issues()],
        "writings": writings,
        "graph": _graph_payload(workspace),
    }


def analyze_text(workspace_id: str, request: WritingTextRequest) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    workspace = registry[workspace_id].workspace
    impact = _impact_for_text(request.body, workspace)
    return {
        "workspace_id": workspace_id,
        "title": request.title,
        "scene_id": request.scene_id,
        "impact": impact,
    }


def _build_star_archive_workspace() -> StoryWorkspace:
    return StoryWorkspace(
        project=StoryProject(
            name="별의 기록 보관소",
            premise="항성 기록 조작으로 식민 함대의 기원을 추적하는 과학소설 서사",
            genre="과학소설 미스터리",
            focus="기록·기억·기술 변화 추적",
        ),
        entities=[
            Character(id="char_rin", name="린", summary="항성 기록을 복원하는 기억 기술자", desires=["삭제된 항성 항로 복원"], fears=["자신의 기억도 편집되었을 가능성"]),
            Character(id="char_noa", name="노아", summary="함대 보안 장교이자 린의 감시자", secrets=["의회의 비밀 명령을 받았다"]),
            Faction(id="faction_oort", name="오르트 의회", summary="식민 함대의 역사 기록을 통제하는 권력 기구", ideology="안정을 위한 기록 통제"),
            Place(id="place_archive", name="기록 보관소", summary="항성 항로와 기억 백업이 저장된 궤도 시설", region="제3궤도"),
            Place(id="place_observatory", name="관측실", summary="삭제된 별빛 신호를 복원하는 밀폐 구역", region="외곽 링"),
        ],
        relations=[
            Relation(id="rel_rin_archive", subject_id="char_rin", predicate="investigates", object_id="place_archive", span=TimelineSpan(start_chapter=1), visibility="public"),
            Relation(id="rel_noa_rin", subject_id="char_noa", predicate="protects", object_id="char_rin", span=TimelineSpan(start_chapter=2), visibility="secret", intensity=0.6),
            Relation(id="rel_oort_archive", subject_id="faction_oort", predicate="controls", object_id="place_archive", span=TimelineSpan(start_chapter=0), visibility="public"),
        ],
        knowledge_facts=[
            KnowledgeFact(id="know_rin_deleted", knower_id="char_rin", fact="항성 기록이 삭제되었다", span=TimelineSpan(start_chapter=2), certainty=0.7, source="복원 로그"),
            KnowledgeFact(id="know_noa_order", knower_id="char_noa", fact="오르트 의회가 기록을 조작했다", span=TimelineSpan(start_chapter=1), certainty=1.0, source="비밀 명령"),
        ],
        events=[
            Event(id="event_archive_lock", name="기록 보관소 봉쇄", event_type="lockdown", chapter=3, participant_ids=["char_rin", "char_noa"], location_id="place_archive", consequence_ids=["access:place_archive:locked"])
        ],
        scenes=[
            Scene(id="scene_signal", chapter=2, pov_character_id="char_rin", location_id="place_observatory", participant_ids=["char_rin", "char_noa"], goal="삭제된 별빛 신호를 복원한다", conflict="노아의 감시와 린의 의심이 충돌한다", revealed_facts=["항성 기록이 삭제되었다"]),
            Scene(id="scene_archive_lock", chapter=3, pov_character_id="char_rin", location_id="place_archive", participant_ids=["char_rin", "char_noa"], goal="봉쇄 전에 핵심 기록을 복사한다", conflict="의회의 봉쇄 절차가 시작된다", revealed_facts=["오르트 의회가 기록을 조작했다"]),
        ],
    )


def _entity_payload(entity) -> dict[str, Any]:
    payload = entity.model_dump()
    payload["type_label"] = ENTITY_TYPE_KOREAN.get(entity.entity_type, entity.entity_type)
    return payload


def _relation_payload(relation: Relation, workspace: StoryWorkspace) -> dict[str, Any]:
    subject = workspace.entities.get(relation.subject_id)
    obj = workspace.entities.get(relation.object_id)
    payload = relation.model_dump()
    payload.update(
        {
            "predicate_label": PREDICATE_KOREAN.get(relation.predicate, relation.predicate),
            "subject_name": subject.name if subject else relation.subject_id,
            "object_name": obj.name if obj else relation.object_id,
            "visibility_label": VISIBILITY_KOREAN.get(relation.visibility, relation.visibility),
        }
    )
    return payload


def _knowledge_payload(fact: KnowledgeFact, workspace: StoryWorkspace) -> dict[str, Any]:
    knower = workspace.entities.get(fact.knower_id)
    payload = fact.model_dump()
    payload["knower_name"] = knower.name if knower else fact.knower_id
    return payload


def _event_payload(event: Event, workspace: StoryWorkspace) -> dict[str, Any]:
    payload = event.model_dump()
    payload["participant_names"] = [workspace.entities.get(entity_id).name if workspace.entities.get(entity_id) else entity_id for entity_id in event.participant_ids]
    payload["location_name"] = workspace.entities.get(event.location_id).name if event.location_id and workspace.entities.get(event.location_id) else event.location_id
    return payload


def _scene_payload(scene: Scene, workspace: StoryWorkspace) -> dict[str, Any]:
    payload = scene.model_dump()
    payload["pov_name"] = workspace.entities.get(scene.pov_character_id).name if workspace.entities.get(scene.pov_character_id) else scene.pov_character_id
    payload["participant_names"] = [workspace.entities.get(entity_id).name if workspace.entities.get(entity_id) else entity_id for entity_id in scene.participant_ids]
    payload["location_name"] = workspace.entities.get(scene.location_id).name if scene.location_id and workspace.entities.get(scene.location_id) else scene.location_id
    payload["validation_issues"] = [_issue_payload(issue, workspace) for issue in workspace.validate_scene(scene.id)]
    return payload


def _issue_payload(issue: dict[str, Any], workspace: StoryWorkspace) -> dict[str, Any]:
    entity = workspace.entities.get(str(issue.get("entity_id", "")))
    return {
        **issue,
        "label": ISSUE_KOREAN.get(str(issue.get("code", "")), str(issue.get("code", ""))),
        "entity_name": entity.name if entity else issue.get("entity_id", ""),
    }


def _writing_payload(writing: dict[str, Any], workspace: StoryWorkspace) -> dict[str, Any]:
    return {
        **writing,
        "episode": int(writing.get("episode") or writing.get("chapter") or 0),
        "ontology_changes": writing.get("ontology_changes", []),
        "impact": _impact_for_text(str(writing.get("body", "")), workspace),
    }


def _impact_for_text(text: str, workspace: StoryWorkspace) -> dict[str, Any]:
    referenced_entities = []
    for entity in workspace.entities.values():
        if entity.name and entity.name in text:
            referenced_entities.append({"entity_id": entity.id, "name": entity.name, "type_label": ENTITY_TYPE_KOREAN.get(entity.entity_type, entity.entity_type)})

    relation_changes = []
    for relation in workspace.relations.values():
        subject = workspace.entities.get(relation.subject_id)
        obj = workspace.entities.get(relation.object_id)
        if subject and obj and subject.name in text and obj.name in text:
            label = PREDICATE_KOREAN.get(relation.predicate, relation.predicate)
            if label in text or relation.predicate in text or _relation_keyword_hit(label, text):
                relation_changes.append({
                    "relation_id": relation.id,
                    "subject_id": relation.subject_id,
                    "subject_name": subject.name,
                    "predicate": label,
                    "object_id": relation.object_id,
                    "object_name": obj.name,
                    "change_type": "강화/언급",
                })
    if "불신" in text:
        _append_pair_relation(relation_changes, workspace, text, "불신")
    if "의심" in text:
        _append_pair_relation(relation_changes, workspace, text, "의심")

    knowledge_changes = []
    for fact in workspace.knowledge_facts.values():
        if fact.fact in text or _fact_keyword_hit(fact.fact, text):
            knower = workspace.entities.get(fact.knower_id)
            knowledge_changes.append({
                "fact_id": fact.id,
                "knower_id": fact.knower_id,
                "knower_name": knower.name if knower else fact.knower_id,
                "fact": fact.fact,
                "change_type": "드러남/강조",
            })

    return {
        "referenced_entities": referenced_entities,
        "relation_changes": relation_changes,
        "knowledge_changes": knowledge_changes,
        "summary": f"엔티티 {len(referenced_entities)}개, 관계 변화 {len(relation_changes)}개, 지식 변화 {len(knowledge_changes)}개 감지",
    }


def _relation_keyword_hit(label: str, text: str) -> bool:
    if label == "불신" and "의심" in text:
        return True
    return False


def _fact_keyword_hit(fact: str, text: str) -> bool:
    if fact == "왕은 독살되었다" and "왕" in text and "독살" in text:
        return True
    if fact == "항성 기록이 삭제되었다" and "항성 기록" in text and "삭제" in text:
        return True
    if fact == "오르트 의회가 기록을 조작했다" and "오르트 의회" in text and "조작" in text:
        return True
    return False


def _append_pair_relation(changes: list[dict[str, Any]], workspace: StoryWorkspace, text: str, predicate: str) -> None:
    names = [entity for entity in workspace.entities.values() if entity.name in text]
    if len(names) < 2:
        return
    existing = {(c["subject_id"], c["object_id"], c["predicate"]) for c in changes}
    subject, obj = names[0], names[1]
    key = (subject.id, obj.id, predicate)
    if key in existing:
        return
    changes.append({
        "relation_id": "텍스트 추론",
        "subject_id": subject.id,
        "subject_name": subject.name,
        "predicate": predicate,
        "object_id": obj.id,
        "object_name": obj.name,
        "change_type": "새 변화 후보",
    })


def _graph_payload(workspace: StoryWorkspace) -> dict[str, Any]:
    entity_nodes = list(workspace.entities.values())
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    degree: dict[str, int] = {entity.id: 0 for entity in entity_nodes}

    synthetic_sources: dict[str, dict[str, Any]] = {}
    for fact in workspace.knowledge_facts.values():
        if fact.knower_id not in workspace.entities:
            synthetic_sources.setdefault(
                fact.knower_id,
                {
                    "id": fact.knower_id,
                    "name": display_name_for_missing_entity(fact.knower_id),
                    "type": "source",
                    "type_label": "서술",
                    "summary": "전지적 서술이나 독자만 아는 정보의 출처입니다.",
                    "span": _span_payload(TimelineSpan()),
                    "span_label": "전체",
                },
            )
            degree[fact.knower_id] = degree.get(fact.knower_id, 0)

    for relation in workspace.relations.values():
        degree[relation.subject_id] = degree.get(relation.subject_id, 0) + 1
        degree[relation.object_id] = degree.get(relation.object_id, 0) + 1
        edge = _relation_payload(relation, workspace)
        edge.update(
            {
                "id": relation.id,
                "kind": "relation",
                "label": edge["predicate_label"],
                "span": _span_payload(relation.span),
                "span_label": _span_label(relation.span),
            }
        )
        edges.append(edge)

    for fact in workspace.knowledge_facts.values():
        degree[fact.knower_id] = degree.get(fact.knower_id, 0) + 1
        degree[fact.id] = degree.get(fact.id, 0) + 1
        knower = workspace.entities.get(fact.knower_id)
        edges.append(
            {
                "id": f"edge_{fact.id}",
                "kind": "knowledge",
                "subject_id": fact.knower_id,
                "subject_name": knower.name if knower else display_name_for_missing_entity(fact.knower_id),
                "predicate": "knows",
                "predicate_label": "알고 있음",
                "label": "알고 있음",
                "object_id": fact.id,
                "object_name": fact.fact,
                "confidence": fact.certainty,
                "certainty": fact.certainty,
                "evidence": source_label_for_graph(fact.source),
                "span": _span_payload(fact.span),
                "span_label": _span_label(fact.span),
            }
        )

    for entity in entity_nodes:
        nodes.append(
            {
                "id": entity.id,
                "name": entity.name,
                "type": entity.entity_type,
                "type_label": ENTITY_TYPE_KOREAN.get(entity.entity_type, entity.entity_type),
                "summary": entity.summary,
                "degree": degree.get(entity.id, 0),
                "span": _span_payload(TimelineSpan()),
                "span_label": "전체",
            }
        )
    nodes.extend({**node, "degree": degree.get(node["id"], 0)} for node in synthetic_sources.values())
    for fact in workspace.knowledge_facts.values():
        nodes.append(
            {
                "id": fact.id,
                "name": fact.fact,
                "type": "knowledge",
                "type_label": "지식",
                "summary": f"{display_name_for_missing_entity(fact.knower_id) if fact.knower_id not in workspace.entities else workspace.entities[fact.knower_id].name}이(가) 알고 있는 사실",
                "degree": degree.get(fact.id, 0),
                "certainty": fact.certainty,
                "source": source_label_for_graph(fact.source),
                "knower_id": fact.knower_id,
                "knower_name": workspace.entities[fact.knower_id].name if fact.knower_id in workspace.entities else display_name_for_missing_entity(fact.knower_id),
                "span": _span_payload(fact.span),
                "span_label": _span_label(fact.span),
            }
        )

    coordinates = _graph_coordinates(len(nodes))
    for index, node in enumerate(nodes):
        node["x"] = coordinates[index][0]
        node["y"] = coordinates[index][1]

    return {
        "layout": "network",
        "nodes": nodes,
        "edges": edges,
        "filters": [
            {"id": "character", "label": "인물"},
            {"id": "faction", "label": "세력"},
            {"id": "place", "label": "장소"},
            {"id": "knowledge", "label": "지식"},
            {"id": "source", "label": "서술"},
        ],
        "timeline": _graph_timeline(workspace),
    }


def _span_payload(span: TimelineSpan) -> dict[str, int | None]:
    return {"start_chapter": span.start_chapter, "end_chapter": span.end_chapter}


def _span_label(span: TimelineSpan) -> str:
    start = span.start_chapter
    end = span.end_chapter
    if start is None and end is None:
        return "전체"
    if start is None:
        return f"{end}장까지"
    if end is None:
        return f"{start}장부터"
    if start == end:
        return f"{start}장"
    return f"{start}~{end}장"


def _graph_timeline(workspace: StoryWorkspace) -> dict[str, Any]:
    chapters = {0}
    for relation in workspace.relations.values():
        if relation.span.start_chapter is not None:
            chapters.add(relation.span.start_chapter)
        if relation.span.end_chapter is not None:
            chapters.add(relation.span.end_chapter)
    for fact in workspace.knowledge_facts.values():
        if fact.span.start_chapter is not None:
            chapters.add(fact.span.start_chapter)
        if fact.span.end_chapter is not None:
            chapters.add(fact.span.end_chapter)
    chapters.update(scene.chapter for scene in workspace.scenes.values())
    chapters.update(event.chapter for event in workspace.events.values())
    sorted_chapters = sorted(chapters)
    return {
        "chapters": sorted_chapters,
        "min_chapter": sorted_chapters[0],
        "max_chapter": sorted_chapters[-1],
        "default_chapter": sorted_chapters[-1],
    }


def display_name_for_missing_entity(entity_id: str) -> str:
    labels = {
        "char_narrator": "서술/독자",
    }
    return labels.get(entity_id, entity_id)


def source_label_for_graph(source: str | None) -> str:
    labels = {
        "anonymous_letter": "익명 편지",
        "omniscient_narration": "전지적 서술",
        "system_log": "시스템 기록",
        "sensor_log": "센서 기록",
    }
    return labels.get(source or "", source or "미상")


def _graph_coordinates(count: int) -> list[tuple[int, int]]:
    if count <= 0:
        return []
    preset = [(50, 22), (78, 46), (64, 78), (30, 74), (18, 40), (50, 50), (82, 78), (18, 78)]
    if count <= len(preset):
        return preset[:count]
    return [(preset[index % len(preset)][0], preset[index % len(preset)][1]) for index in range(count)]
