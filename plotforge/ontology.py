from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class TimelineSpan(BaseModel):
    start_chapter: int | None = Field(default=None, ge=0)
    end_chapter: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_bounds(self) -> "TimelineSpan":
        if self.start_chapter is not None and self.end_chapter is not None and self.start_chapter > self.end_chapter:
            raise ValueError("start_chapter must be <= end_chapter")
        return self

    def contains(self, chapter: int) -> bool:
        if self.start_chapter is not None and chapter < self.start_chapter:
            return False
        if self.end_chapter is not None and chapter > self.end_chapter:
            return False
        return True


class Entity(BaseModel):
    entity_type: str
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    summary: str = ""
    tags: list[str] = Field(default_factory=list)


class Character(Entity):
    entity_type: Literal["character"] = "character"
    desires: list[str] = Field(default_factory=list)
    fears: list[str] = Field(default_factory=list)
    secrets: list[str] = Field(default_factory=list)


class Faction(Entity):
    entity_type: Literal["faction"] = "faction"
    ideology: str = ""


class Place(Entity):
    entity_type: Literal["place"] = "place"
    region: str = ""


EntityNode = Annotated[Character | Faction | Place, Field(discriminator="entity_type")]


class Relation(BaseModel):
    id: str = Field(min_length=1)
    subject_id: str = Field(min_length=1)
    predicate: str = Field(min_length=1)
    object_id: str = Field(min_length=1)
    span: TimelineSpan = Field(default_factory=TimelineSpan)
    visibility: Literal["public", "private", "secret"] = "private"
    intensity: float | None = Field(default=None, ge=0, le=1)


class KnowledgeFact(BaseModel):
    id: str = Field(min_length=1)
    knower_id: str = Field(min_length=1)
    fact: str = Field(min_length=1)
    span: TimelineSpan = Field(default_factory=TimelineSpan)
    certainty: float = Field(default=1.0, ge=0, le=1)
    source: str = ""


class Event(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    event_type: str = Field(min_length=1)
    chapter: int = Field(ge=0)
    participant_ids: list[str] = Field(default_factory=list)
    location_id: str | None = None
    consequence_ids: list[str] = Field(default_factory=list)


class Scene(BaseModel):
    id: str = Field(min_length=1)
    chapter: int = Field(ge=0)
    pov_character_id: str = Field(min_length=1)
    location_id: str | None = None
    participant_ids: list[str] = Field(default_factory=list)
    goal: str = ""
    conflict: str = ""
    revealed_facts: list[str] = Field(default_factory=list)


class StoryProject(BaseModel):
    name: str
    premise: str
    genre: str
    focus: str


class StoryWorkspace(BaseModel):
    project: StoryProject
    entities: dict[str, EntityNode] = Field(default_factory=dict)
    relations: dict[str, Relation] = Field(default_factory=dict)
    knowledge_facts: dict[str, KnowledgeFact] = Field(default_factory=dict)
    events: dict[str, Event] = Field(default_factory=dict)
    scenes: dict[str, Scene] = Field(default_factory=dict)
    # Writer-approved setting updates, attached only on copies handed to the AI.
    approved_notes: list[str] = Field(default_factory=list)

    @field_validator("entities", "relations", "knowledge_facts", "events", "scenes", mode="before")
    @classmethod
    def normalize_collection(cls, value):
        if value is None:
            return {}
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {item["id"] if isinstance(item, dict) else item.id: item for item in value}
        raise TypeError("workspace collections must be dicts or lists")

    def active_relations_for(self, subject_id: str, *, chapter: int) -> list[Relation]:
        return [
            relation
            for relation in self.relations.values()
            if relation.subject_id == subject_id and relation.span.contains(chapter)
        ]

    def knowledge_for(self, knower_id: str, *, chapter: int) -> list[KnowledgeFact]:
        return [
            fact
            for fact in self.knowledge_facts.values()
            if fact.knower_id == knower_id and fact.span.contains(chapter)
        ]

    def validate_scene(self, scene_id: str) -> list[dict[str, str | int]]:
        scene = self.scenes[scene_id]
        issues: list[dict[str, str | int]] = []
        deceased_ids = self._deceased_participants_before(scene.chapter)
        for participant_id in scene.participant_ids:
            if participant_id in deceased_ids:
                issues.append(
                    {
                        "code": "dead_participant",
                        "scene_id": scene.id,
                        "entity_id": participant_id,
                        "fact": "",
                        "chapter": scene.chapter,
                    }
                )

        known_facts = {fact.fact for fact in self.knowledge_for(scene.pov_character_id, chapter=scene.chapter)}
        for fact in scene.revealed_facts:
            if fact not in known_facts:
                issues.append(
                    {
                        "code": "pov_knowledge_leak",
                        "scene_id": scene.id,
                        "entity_id": scene.pov_character_id,
                        "fact": fact,
                        "chapter": scene.chapter,
                    }
                )
        return issues

    def summary(self) -> dict[str, int]:
        return {
            "entity_count": len(self.entities),
            "relation_count": len(self.relations),
            "knowledge_count": len(self.knowledge_facts),
            "event_count": len(self.events),
            "scene_count": len(self.scenes),
        }

    def all_scene_issues(self) -> list[dict[str, str | int]]:
        issues: list[dict[str, str | int]] = []
        for scene_id in self.scenes:
            issues.extend(self.validate_scene(scene_id))
        return issues

    def _deceased_participants_before(self, chapter: int) -> set[str]:
        deceased: set[str] = set()
        for event in self.events.values():
            if event.chapter > chapter:
                continue
            consequences = set(event.consequence_ids)
            for participant_id in event.participant_ids:
                if event.event_type == "death" or f"status:{participant_id}:dead" in consequences:
                    deceased.add(participant_id)
        return deceased



def build_demo_workspace() -> StoryWorkspace:
    return StoryWorkspace(
        project=StoryProject(
            name="PlotForge Demo",
            premise="왕의 죽음을 둘러싼 거짓말과 혈통 비밀을 추적하는 궁정 미스터리",
            genre="Fantasy Mystery",
            focus="ontology-driven drafting and continuity validation",
        ),
        entities=[
            Character(
                id="char_arin",
                name="아린",
                summary="북부 귀족의 사생아이자 진실 추적자",
                desires=["왕의 죽음의 진실 규명"],
                secrets=["왕의 핏줄이라는 의혹"],
            ),
            Character(id="char_sion", name="시온", summary="왕실 기사이자 사건의 생존 증인"),
            Faction(id="faction_north", name="북부파", summary="왕권 견제를 노리는 귀족 세력", ideology="분권"),
            Place(id="place_palace", name="왕궁", summary="독살 사건이 벌어진 중심 무대", region="수도"),
            Place(id="place_gate", name="북문", summary="국경으로 향하는 관문", region="북부 변경"),
        ],
        relations=[
            Relation(
                id="rel_arin_member",
                subject_id="char_arin",
                predicate="member_of",
                object_id="faction_north",
                span=TimelineSpan(start_chapter=1),
                visibility="public",
            ),
            Relation(
                id="rel_arin_sion",
                subject_id="char_arin",
                predicate="distrusts",
                object_id="char_sion",
                span=TimelineSpan(start_chapter=3, end_chapter=8),
                visibility="private",
                intensity=0.8,
            ),
        ],
        knowledge_facts=[
            KnowledgeFact(
                id="know_arin_poison",
                knower_id="char_arin",
                fact="왕은 독살되었다",
                span=TimelineSpan(start_chapter=2),
                certainty=0.4,
                source="anonymous_letter",
            ),
            KnowledgeFact(
                id="know_reader_bloodline",
                knower_id="char_narrator",
                fact="아린은 왕의 사생아다",
                span=TimelineSpan(start_chapter=6),
                certainty=1.0,
                source="omniscient_narration",
            ),
        ],
        events=[
            Event(
                id="event_king_poisoning",
                name="왕의 독살 사건",
                event_type="murder",
                chapter=1,
                participant_ids=["char_arin", "char_sion"],
                location_id="place_palace",
                consequence_ids=["knowledge:know_arin_poison", "scene:scene_trial"],
            )
        ],
        scenes=[
            Scene(
                id="scene_trial",
                chapter=4,
                pov_character_id="char_arin",
                location_id="place_palace",
                participant_ids=["char_arin", "char_sion"],
                goal="시온이 무엇을 숨기는지 떠본다",
                conflict="충성심과 의심이 부딪힌다",
                revealed_facts=["왕은 독살되었다"],
            ),
            Scene(
                id="scene_gate",
                chapter=7,
                pov_character_id="char_arin",
                location_id="place_gate",
                participant_ids=["char_arin", "char_sion"],
                goal="도망친 사제를 붙잡는다",
                conflict="진실을 모르는 채 추궁한다",
                revealed_facts=["아린은 왕의 사생아다"],
            ),
        ],
    )
