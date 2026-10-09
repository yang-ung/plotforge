from __future__ import annotations

from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
import threading
from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, Field, model_validator

from plotforge import storage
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


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1)
    premise: str = Field(min_length=1)
    genre: str = Field(default="장르 미정")
    focus: str = Field(default="설정 기반 집필")
    characters: list[str] = Field(default_factory=list)
    factions: list[str] = Field(default_factory=list)
    places: list[str] = Field(default_factory=list)
    core_relations: list[str] = Field(default_factory=list)
    initial_knowledge: list[str] = Field(default_factory=list)
    opening_scenes: list[str] = Field(default_factory=list)
    plot_hooks: list[str] = Field(default_factory=list)


class WritingTextRequest(BaseModel):
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    scene_id: str | None = None


class UpdateWritingRequest(BaseModel):
    title: str = Field(min_length=1)
    body: str = Field(default="")
    change_note: str = Field(default="사용자 원고 저장")


class CreateWritingRequest(BaseModel):
    title: str = Field(default="")
    body: str = Field(default="")


class NextEpisodeRequest(BaseModel):
    episode_goal: str = Field(min_length=1)
    tone: str = Field(default="장편 연재 톤")
    writing_id: str | None = None


class ParagraphEditRequest(BaseModel):
    paragraph_index: int = Field(ge=0)
    instruction: str = Field(min_length=1)
    apply: bool = False


class StaleRevisionError(ValueError):
    """The manuscript changed after the AI preview was made."""


class WritingAiEditRequest(BaseModel):
    instruction: str = Field(min_length=1)
    apply: bool = False
    model: str | None = None
    base_revision: int | None = None
    # When applying a preview the writer already reviewed, the client sends the
    # previewed body back so the saved text is exactly what they saw.
    revised_body: str | None = None
    ontology_update_candidates: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _previewed_body_needs_revision(self) -> "WritingAiEditRequest":
        if self.apply and self.revised_body is not None and self.base_revision is None:
            raise ValueError("미리보기를 적용하려면 base_revision이 필요해요.")
        return self


class OntologyAgentChatRequest(BaseModel):
    prompt: str = Field(min_length=1)
    conversation_history: list[dict[str, str]] = Field(default_factory=list)
    model: str | None = None


class WritingOntologyExtractRequest(BaseModel):
    instruction: str = Field(default="이 회차 원고에서 신규/변경/충돌 온톨로지 후보를 추출")
    model: str | None = None


class StoryHookUpdateRequest(BaseModel):
    status: str = Field(min_length=1)
    note: str = Field(default="")


@dataclass(frozen=True)
class WorkspaceBundle:
    id: str
    workspace: StoryWorkspace
    writings: list[dict[str, Any]]


# Each signed-in user gets their own store (and file); None is the single-user store
# used when login is off. The request's user is carried in a context variable.
_CURRENT_USER_ID: ContextVar[str | None] = ContextVar("plotforge_current_user_id", default=None)
_UNLOADED = object()


@dataclass
class _UserStore:
    workspaces: dict[str, WorkspaceBundle] = field(default_factory=dict)
    writing_overrides: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    writing_additions: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    ontology_decisions: dict[str, dict[str, str]] = field(default_factory=dict)
    ontology_candidates: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    story_hook_overrides: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    # Built-in sample works and episodes can't be removed from the code, so deleting one hides it.
    hidden_workspaces: list[str] = field(default_factory=list)
    hidden_writings: dict[str, list[str]] = field(default_factory=dict)
    loaded_path: Any = _UNLOADED


_STORES: dict[str | None, _UserStore] = {}
_STORES_LOCK = threading.Lock()


def _current_store() -> _UserStore:
    user_id = _CURRENT_USER_ID.get()
    with _STORES_LOCK:
        store = _STORES.get(user_id)
        if store is None:
            store = _STORES[user_id] = _UserStore()
        return store


class _StoreDict(MutableMapping):
    """Module-level view of one field of the current user's store."""

    def __init__(self, field_name: str) -> None:
        self._field_name = field_name

    def _data(self) -> dict[str, Any]:
        return getattr(_current_store(), self._field_name)

    def __getitem__(self, key: str) -> Any:
        return self._data()[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self._data()[key] = value

    def __delitem__(self, key: str) -> None:
        del self._data()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data())

    def __len__(self) -> int:
        return len(self._data())

    def clear(self) -> None:
        self._data().clear()


_CUSTOM_WORKSPACES: MutableMapping[str, WorkspaceBundle] = _StoreDict("workspaces")
_CUSTOM_WRITING_OVERRIDES: MutableMapping[str, dict[str, dict[str, Any]]] = _StoreDict("writing_overrides")
_CUSTOM_WRITING_ADDITIONS: MutableMapping[str, list[dict[str, Any]]] = _StoreDict("writing_additions")
_CUSTOM_ONTOLOGY_DECISIONS: MutableMapping[str, dict[str, str]] = _StoreDict("ontology_decisions")
_CUSTOM_ONTOLOGY_CANDIDATES: MutableMapping[str, list[dict[str, Any]]] = _StoreDict("ontology_candidates")
_CUSTOM_STORY_HOOK_OVERRIDES: MutableMapping[str, dict[str, dict[str, Any]]] = _StoreDict("story_hook_overrides")


def set_current_user(user_id: str | None) -> Token:
    return _CURRENT_USER_ID.set(user_id)


def reset_current_user(token: Token) -> None:
    _CURRENT_USER_ID.reset(token)


@contextmanager
def as_user(user_id: str | None) -> Iterator[None]:
    token = set_current_user(user_id)
    try:
        yield
    finally:
        reset_current_user(token)


def _reset_loaded_stores() -> None:
    """Forget what was loaded so the next access re-reads each store's file."""
    with _STORES_LOCK:
        _STORES.clear()

STORY_HOOK_STATUS_LABELS = {
    "open": "미회수",
    "active": "진행 중",
    "resolved": "회수 완료",
    "dropped": "폐기",
}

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
    _load_custom_workspaces()
    royal = build_demo_workspace()
    royal.project = StoryProject(
        name="왕궁 독살 미스터리",
        premise="왕의 독살과 금지된 혈통을 둘러싼 궁정 미스터리",
        genre="판타지 미스터리",
        focus="관계·지식·장면 검증 기반 집필",
    )
    star = _build_star_archive_workspace()
    registry = {
        "royal-mystery": WorkspaceBundle(
            id="royal-mystery",
            workspace=royal,
            writings=[
                {
                    "id": "episode_royal_01",
                    "episode": 1,
                    "title": "1화 · 독이 든 축배",
                    "scene_id": "scene_trial",
                    "chapter": 4,
                    "body": "아린은 왕궁의 연회장에서 왕이 독살되었다는 익명 편지를 받았다. 북부파 소속인 아린은 침묵했고, 시온은 아린에게 왕궁 밖으로 나가지 말라고 경고했다.",
                    "ontology_changes": [
                        {"change_type": "추가", "target_type": "지식", "target_name": "익명 편지의 발신자", "description": "왕의 독살을 알린 편지의 출처가 아직 설정집에 확정되지 않았다."},
                        {"change_type": "추가", "target_type": "상태", "target_name": "아린의 공개 입장: 침묵", "description": "북부파 소속인 아린이 공개적으로는 독살 의혹을 숨긴 상태다."},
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
                        {"change_type": "수정", "target_type": "관계", "target_name": "시온 → 은폐 → 독살 정황", "description": "시온이 독살 사실을 알고도 숨긴 정황을 별도 관계 후보로 검토한다."},
                        {"change_type": "추가", "target_type": "사건", "target_name": "북부파 밀사 도주", "description": "북부파 밀사가 다음 추적 장면의 원인이 된다."},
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
    registry.update(_CUSTOM_WORKSPACES)
    _apply_writing_overrides(registry)
    for workspace_id, hidden in _current_store().hidden_writings.items():
        bundle = registry.get(workspace_id)
        if bundle:
            bundle.writings[:] = [writing for writing in bundle.writings if str(writing.get("id")) not in hidden]
    return registry


def workspace_for_ai(workspace_id: str) -> StoryWorkspace:
    """The workspace plus the writer's approved setting updates, for AI prompts."""
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    notes = [
        f"[{candidate.get('change_type') or '변경'} · {candidate.get('target_type') or '설정'}] {candidate.get('target_name') or ''}: {candidate.get('description') or ''}".rstrip(": ")
        for candidate in ontology_candidates_for_bundle(workspace_id, bundle, include_decided=True)
        if candidate.get("status") == "approved"
    ]
    return bundle.workspace.model_copy(update={"approved_notes": notes})


def list_workspaces() -> list[dict[str, Any]]:
    # A hidden sample work stays loadable by id (older links and defaults keep working);
    # it just isn't offered in the list any more.
    registry = build_workspace_registry()
    hidden = set(_current_store().hidden_workspaces)
    return [
        {
            "id": bundle.id,
            "name": bundle.workspace.project.name,
            "premise": bundle.workspace.project.premise,
            "summary": bundle.workspace.summary(),
        }
        for bundle in registry.values()
        if bundle.id not in hidden
    ]


class DeleteRefusedError(ValueError):
    """Deleting this would leave nothing to work on (message is shown as-is)."""


def delete_workspace(workspace_id: str) -> dict[str, Any]:
    with _UPDATE_WRITING_LOCK:
        visible = [item["id"] for item in list_workspaces()]
        if workspace_id not in visible:
            raise KeyError(workspace_id)
        if len(visible) <= 1:
            raise DeleteRefusedError("작품이 하나는 남아 있어야 해요. 새 작품을 만든 뒤 지워 주세요.")
        store = _current_store()
        if workspace_id in store.workspaces:
            del store.workspaces[workspace_id]
            for per_workspace in (
                store.writing_overrides,
                store.writing_additions,
                store.ontology_decisions,
                store.ontology_candidates,
                store.story_hook_overrides,
                store.hidden_writings,
            ):
                per_workspace.pop(workspace_id, None)
        else:
            store.hidden_workspaces.append(workspace_id)
        _save_custom_workspaces()
        return {"deleted": workspace_id, "workspaces": list_workspaces()}


def delete_writing(workspace_id: str, writing_id: str) -> dict[str, Any]:
    with _UPDATE_WRITING_LOCK:
        registry = build_workspace_registry()
        if workspace_id not in registry:
            raise KeyError(workspace_id)
        bundle = registry[workspace_id]
        if not any(str(writing.get("id")) == writing_id for writing in bundle.writings):
            raise KeyError(writing_id)
        if len(bundle.writings) <= 1:
            raise DeleteRefusedError("작품에 화가 하나는 남아 있어야 해요.")
        store = _current_store()
        additions = store.writing_additions.get(workspace_id, [])
        added = any(str(item.get("id")) == writing_id for item in additions)
        store.writing_additions[workspace_id] = [item for item in additions if str(item.get("id")) != writing_id]
        store.writing_overrides.get(workspace_id, {}).pop(writing_id, None)
        custom = store.workspaces.get(workspace_id)
        if custom is not None:
            custom.writings[:] = [item for item in custom.writings if str(item.get("id")) != writing_id]
        elif not added:
            store.hidden_writings.setdefault(workspace_id, []).append(writing_id)
        _save_custom_workspaces()
        return {"deleted": writing_id, "workspace_id": workspace_id}


def workspace_payload(workspace_id: str) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    workspace = bundle.workspace
    writings = [_writing_payload(writing, workspace) for writing in bundle.writings]
    all_candidates = ontology_candidates_for_bundle(workspace_id, bundle, include_decided=True)
    candidates = ontology_candidates_for_bundle(workspace_id, bundle)
    approved_candidates = [candidate for candidate in all_candidates if candidate["status"] == "approved"]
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
        "story_hooks": story_hooks_for_bundle(workspace_id, bundle, writings=writings),
        "ontology_candidates": candidates,
        "approved_updates": approved_candidates,
        "graph": _graph_payload(workspace, approved_candidates),
    }



def create_workspace(request: CreateWorkspaceRequest) -> dict[str, Any]:
    workspace_id = _unique_workspace_id(request.name)
    workspace = _workspace_from_request(workspace_id, request)
    writings = [
        {
            "id": f"episode_{workspace_id}_01",
            "episode": 1,
            "title": f"1화 · {_episode_title_from_request(request)}",
            "scene_id": "scene_opening",
            "chapter": 1,
            "body": _opening_body_from_request(request),
            "ontology_changes": [
                {"change_type": "추가", "target_type": "세계관", "target_name": request.name, "description": "새 워크스페이스 생성 시 초기 설정으로 등록됩니다."},
                {"change_type": "추가", "target_type": "후킹", "target_name": (request.plot_hooks or ["첫 사건의 의문"])[0], "description": "오프닝 회차에서 독자 약속으로 사용할 후보입니다."},
            ],
        }
    ]
    _CUSTOM_WORKSPACES[workspace_id] = WorkspaceBundle(id=workspace_id, workspace=workspace, writings=writings)
    _save_custom_workspaces()
    return workspace_payload(workspace_id)


_UPDATE_WRITING_LOCK = threading.Lock()


def update_writing(
    workspace_id: str,
    writing_id: str,
    request: UpdateWritingRequest,
    *,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Save a new revision; with expected_revision, refuse if the episode moved on."""
    with _UPDATE_WRITING_LOCK:
        return _update_writing(workspace_id, writing_id, request, expected_revision=expected_revision)


def _update_writing(
    workspace_id: str,
    writing_id: str,
    request: UpdateWritingRequest,
    *,
    expected_revision: int | None,
) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    existing = next((writing for writing in bundle.writings if writing.get("id") == writing_id), None)
    if existing is None:
        raise KeyError(writing_id)

    prior_versions = list(existing.get("versions") or [])
    current_revision = int(existing.get("revision") or len(prior_versions) + 1)
    if expected_revision is not None and expected_revision != current_revision:
        raise StaleRevisionError("AI가 수정하는 동안 원고가 바뀌었어요. 다시 시도해 주세요.")
    version_entry = {
        "revision": current_revision,
        "title": existing.get("title", ""),
        "body": existing.get("body", ""),
        "saved_at": _utc_now_iso(),
        "change_note": request.change_note or "사용자 원고 저장",
    }
    updated = {
        **existing,
        "title": request.title,
        "body": request.body,
        "revision": current_revision + 1,
        "updated_at": _utc_now_iso(),
        "versions": [version_entry, *prior_versions],
    }
    _CUSTOM_WRITING_OVERRIDES.setdefault(workspace_id, {})[writing_id] = updated
    _save_custom_workspaces()
    workspace = bundle.workspace
    return {
        "workspace_id": workspace_id,
        "writing": _writing_payload(updated, workspace),
    }


_CREATE_WRITING_LOCK = threading.Lock()


def create_writing(workspace_id: str, request: CreateWritingRequest) -> dict[str, Any]:
    with _CREATE_WRITING_LOCK:
        return _create_writing(workspace_id, request)


def _create_writing(workspace_id: str, request: CreateWritingRequest) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    episode = max((int(item.get("episode") or item.get("chapter") or 0) for item in bundle.writings), default=0) + 1
    chapter = max((int(item.get("chapter") or item.get("episode") or 0) for item in bundle.writings), default=0) + 1
    existing_ids = {str(item.get("id")) for item in bundle.writings}
    writing_id = f"episode_{workspace_id}_{episode:02d}"
    suffix = 2
    while writing_id in existing_ids:
        writing_id = f"episode_{workspace_id}_{episode:02d}_{suffix}"
        suffix += 1
    title = request.title.strip() or "제목 없음"
    if not re.match(r"^\d+화 · ", title):
        title = f"{episode}화 · {title}"
    now = _utc_now_iso()
    writing = {
        "id": writing_id,
        "episode": episode,
        "title": title,
        "scene_id": "",
        "chapter": chapter,
        "body": request.body,
        "ontology_changes": [],
        "revision": 1,
        "created_at": now,
        "updated_at": now,
        "versions": [],
    }
    _CUSTOM_WRITING_ADDITIONS.setdefault(workspace_id, []).append(writing)
    _save_custom_workspaces()
    return {"workspace_id": workspace_id, "writing": _writing_payload(writing, bundle.workspace)}


def edit_writing_paragraph(workspace_id: str, writing_id: str, request: ParagraphEditRequest) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    workspace = bundle.workspace
    existing = next((writing for writing in bundle.writings if writing.get("id") == writing_id), None)
    if existing is None:
        raise KeyError(writing_id)
    paragraphs = _split_paragraphs(str(existing.get("body", "")))
    if request.paragraph_index >= len(paragraphs):
        raise KeyError(str(request.paragraph_index))
    original = paragraphs[request.paragraph_index]
    revised = _revise_paragraph(original, request.instruction)
    paragraphs[request.paragraph_index] = revised
    updated_body = "\n\n".join(paragraphs)
    conflict_issues = _paragraph_conflict_issues(updated_body, workspace, existing)
    payload: dict[str, Any] = {
        "workspace_id": workspace_id,
        "writing_id": writing_id,
        "paragraph_index": request.paragraph_index,
        "original_paragraph": original,
        "revised_paragraph": revised,
        "diff": {"before": original, "after": revised},
        "conflict_issues": conflict_issues,
    }
    if request.apply:
        applied = update_writing(
            workspace_id,
            writing_id,
            UpdateWritingRequest(
                title=str(existing.get("title") or "회차 원고"),
                body=updated_body,
                change_note=f"선택 문단 AI 수정: {request.instruction}",
            ),
        )
        payload["writing"] = applied["writing"]
    return payload


def edit_writing_with_ai(
    workspace_id: str,
    writing_id: str,
    request: WritingAiEditRequest,
    *,
    codex_service: Any | None = None,
) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    workspace = bundle.workspace
    existing = next((writing for writing in bundle.writings if writing.get("id") == writing_id), None)
    if existing is None:
        raise KeyError(writing_id)
    original_body = str(existing.get("body", ""))
    context = _agent_context_for_workspace(workspace, bundle, manuscript=existing)
    title = str(existing.get("title") or "화 원고")
    model = request.model
    current_revision = int(existing.get("revision") or len(existing.get("versions") or []) + 1)
    if request.apply and request.base_revision is not None and request.base_revision != current_revision:
        raise StaleRevisionError("미리보기 이후 원고가 바뀌었어요. 미리보기를 다시 만들어 주세요.")
    if request.apply and request.revised_body is not None:
        revised_body = request.revised_body
        raw_candidates = request.ontology_update_candidates
    else:
        if codex_service is None or not hasattr(codex_service, "revise_writing"):
            raise RuntimeError("AI 서비스가 연결되어 있지 않아 원고를 수정할 수 없어요.")
        agent_payload = codex_service.revise_writing(
            {
                "workspace_id": workspace_id,
                "writing_id": writing_id,
                "instruction": request.instruction,
                "model": request.model,
            },
            context=context,
        )
        revised_body = str(agent_payload.get("body") or "").strip()
        if not revised_body:
            raise ValueError("AI가 수정한 원고를 돌려주지 않았어요.")
        raw_candidates = agent_payload.get("ontology_changes") or []
        model = agent_payload.get("model") or model
    candidates = _normalize_agent_ontology_candidates(
        workspace_id,
        [candidate for candidate in raw_candidates if isinstance(candidate, dict)],
        source="writing_ai_edit",
        title=title,
    )
    payload: dict[str, Any] = {
        "workspace_id": workspace_id,
        "writing_id": writing_id,
        "model": model,
        "base_revision": current_revision,
        "original_body": original_body,
        "revised_body": revised_body,
        "diff": {"before": original_body, "after": revised_body},
        "conflict_issues": _paragraph_conflict_issues(revised_body, workspace, existing),
        "ontology_update_candidates": candidates,
        "agent_context": context,
        "workflow": ["현재 설정 기반 흐름 구성", "원고 작성", "설정 변화 확인"],
    }
    if request.apply:
        applied = update_writing(
            workspace_id,
            writing_id,
            UpdateWritingRequest(title=title, body=revised_body, change_note=f"AI 수정: {request.instruction}"),
            expected_revision=current_revision,
        )
        payload["writing"] = applied["writing"]
        if candidates:
            payload["ontology_update_candidates"] = _add_custom_ontology_candidates(workspace_id, candidates)
    return payload


def chat_about_ontology(workspace_id: str, request: OntologyAgentChatRequest, *, codex_service: Any | None = None) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    context = _agent_context_for_workspace(bundle.workspace, bundle)
    history = [turn for turn in request.conversation_history if isinstance(turn, dict)][-8:]
    agent_request = {
        "workspace_id": workspace_id,
        "prompt": request.prompt,
        "model": request.model,
        "conversation_history": history,
    }
    if codex_service is not None and hasattr(codex_service, "chat_about_ontology"):
        agent_payload = codex_service.chat_about_ontology(agent_request, context=context)
    else:
        agent_payload = {
            "model": request.model or "local-fallback",
            "answer": "설정 Agent 서비스가 연결되지 않아 후보를 생성하지 않았습니다.",
            "raw_text": "",
            "ontology_candidates": [],
        }
    answer = str(agent_payload.get("answer") or "")
    candidates = _normalize_agent_ontology_candidates(
        workspace_id,
        agent_payload.get("ontology_candidates") or [],
        source="ontology_agent_chat",
        title="온톨로지 Agent 응답",
    )
    if candidates:
        candidates = _add_custom_ontology_candidates(workspace_id, candidates)
    return {
        "workspace_id": workspace_id,
        "model": agent_payload.get("model") or request.model,
        "answer": answer,
        "raw_text": agent_payload.get("raw_text") or answer,
        "conversation_history": history + [{"role": "user", "content": request.prompt}, {"role": "assistant", "content": answer}],
        "context": context,
        "writings_context_delivered": bool(context.get("writings")),
        "extracted_candidates": candidates,
        "workflow": ["전체 설정 확인", "Agent 응답 생성", "응답 JSON에서 설정 요소 분리", "승인 후 관계도 반영"],
    }


def extract_ontology_from_writing(
    workspace_id: str,
    writing_id: str,
    request: WritingOntologyExtractRequest,
    *,
    codex_service: Any | None = None,
) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    writing = next((item for item in bundle.writings if item.get("id") == writing_id), None)
    if writing is None:
        raise KeyError(writing_id)
    context = _agent_context_for_workspace(bundle.workspace, bundle, manuscript=writing)
    agent_request = {
        "workspace_id": workspace_id,
        "writing_id": writing_id,
        "title": str(writing.get("title") or ""),
        "episode": writing.get("episode") or writing.get("chapter"),
        "chapter": writing.get("chapter") or writing.get("episode"),
        "body": str(writing.get("body") or ""),
        "instruction": request.instruction,
        "model": request.model,
    }
    if codex_service is not None and hasattr(codex_service, "extract_ontology_from_writing"):
        agent_payload = codex_service.extract_ontology_from_writing(agent_request, context=context)
    else:
        agent_payload = {
            "model": request.model or "local-fallback",
            "answer": "설정 감지 Agent 서비스가 연결되지 않아 후보를 생성하지 않았습니다.",
            "raw_text": "",
            "ontology_candidates": [],
            "conflicts": [],
        }
    answer = str(agent_payload.get("answer") or "")
    candidates = _normalize_agent_ontology_candidates(
        workspace_id,
        agent_payload.get("ontology_candidates") or [],
        source="writing_ontology_extract",
        title=str(writing.get("title") or "회차 원고 온톨로지 추출"),
    )
    if candidates:
        candidates = _add_custom_ontology_candidates(workspace_id, candidates)
    return {
        "workspace_id": workspace_id,
        "writing_id": writing_id,
        "model": agent_payload.get("model") or request.model,
        "answer": answer,
        "raw_text": agent_payload.get("raw_text") or answer,
        "writing": _writing_payload(writing, bundle.workspace),
        "context": context,
        "extracted_candidates": candidates,
        "conflicts": agent_payload.get("conflicts") or [],
        "workflow": ["회차 원고 읽기", "기존 설정과 비교", "응답 JSON에서 후보 분리", "승인 후 관계도 반영"],
    }


def check_writing_consistency(workspace_id: str, writing_id: str) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    workspace = bundle.workspace
    writing = next((item for item in bundle.writings if item.get("id") == writing_id), None)
    if writing is None:
        raise KeyError(writing_id)

    body = str(writing.get("body") or "")
    impact = _impact_for_text(body, workspace)
    episode = int(writing.get("episode") or writing.get("chapter") or 0)
    chapter = int(writing.get("chapter") or writing.get("episode") or 0)
    scene_id = str(writing.get("scene_id") or "")
    scene = workspace.scenes.get(scene_id)
    checks: list[dict[str, Any]] = []

    if not scene_id:
        checks.append(
            {
                "type": "scene_link",
                "status": "ok",
                "label": "장면 미연결",
                "detail": "이 화는 아직 설정의 장면과 연결되지 않았습니다.",
            }
        )
    elif scene is None:
        checks.append(
            {
                "type": "scene_link",
                "status": "warn",
                "label": "장면 연결 확인 필요",
                "detail": f"원고가 연결한 장면 ID({scene_id or '없음'})가 현재 설정 장면 목록에 없습니다.",
            }
        )
    elif scene.chapter != chapter:
        checks.append(
            {
                "type": "scene_link",
                "status": "warn",
                "label": "시간축 불일치",
                "detail": f"원고는 {chapter}장, 연결 장면은 {scene.chapter}장입니다. 화/장 기준을 맞춰야 합니다.",
            }
        )
    else:
        checks.append(
            {
                "type": "scene_link",
                "status": "ok",
                "label": "장면 연결 정상",
                "detail": f"{chapter}장 장면과 원고 시간축이 일치합니다.",
            }
        )

    if scene_id in workspace.scenes:
        for issue in workspace.validate_scene(scene_id):
            checks.append(
                {
                    "type": "scene_validation",
                    "status": "warn",
                    "label": ISSUE_KOREAN.get(str(issue.get("code")), str(issue.get("code"))),
                    "detail": str(issue.get("entity_id") or issue),
                }
            )

    pending_candidates = [
        candidate
        for candidate in ontology_candidates_for_bundle(workspace_id, bundle)
        if str(candidate.get("writing_id") or "") == writing_id or int(candidate.get("episode") or 0) == episode
    ]
    checks.append(
        {
            "type": "pending_ontology",
            "status": "warn" if pending_candidates else "ok",
            "label": "설정 후보 처리 상태",
            "detail": f"이 화와 연결된 검토 대기 후보 {len(pending_candidates)}개가 있습니다." if pending_candidates else "이 화와 연결된 검토 대기 후보가 없습니다.",
        }
    )

    checks.append(
        {
            "type": "ontology_impact",
            "status": "ok" if impact["referenced_entities"] else "warn",
            "label": "원고-설정 연결 밀도",
            "detail": f"언급 설정 {len(impact['referenced_entities'])}개 · 관계 변화 {len(impact['relation_changes'])}개 · 지식 변화 {len(impact['knowledge_changes'])}개를 감지했습니다.",
        }
    )

    warn_count = sum(1 for item in checks if item["status"] == "warn")
    if warn_count >= 2:
        verdict = {"status": "warn", "label": "점검 필요", "detail": f"경고 {warn_count}개를 먼저 처리하면 원고와 설정 흐름이 안정됩니다."}
    elif warn_count == 1:
        verdict = {"status": "caution", "label": "주의", "detail": "확인할 항목 1개가 있습니다."}
    else:
        verdict = {"status": "ok", "label": "안정", "detail": "장면 연결, 후보 처리, 설정 감지가 안정적입니다."}

    next_actions = ["설정 변화 감지로 신규/변경/충돌 후보를 최신화하세요."]
    if pending_candidates:
        next_actions.append("설정/관계 탭에서 이 화의 검토 대기 후보를 승인/반려하세요.")
    if any(item["type"] == "scene_link" and item["status"] == "warn" for item in checks):
        next_actions.append("원고의 연결 장면 ID와 작품 시간축 장 번호를 정리하세요.")
    if not impact["referenced_entities"]:
        next_actions.append("원고에 핵심 인물·장소·세력을 명시해 그래프 연결성을 높이세요.")

    return {
        "workspace_id": workspace_id,
        "writing_id": writing_id,
        "episode": episode,
        "chapter": chapter,
        "writing": _writing_payload(writing, workspace),
        "verdict": verdict,
        "metrics": {
            "referenced_entities": len(impact["referenced_entities"]),
            "relation_changes": len(impact["relation_changes"]),
            "knowledge_changes": len(impact["knowledge_changes"]),
            "pending_candidates": len(pending_candidates),
            "warnings": warn_count,
        },
        "checks": checks,
        "pending_candidates": pending_candidates,
        "next_actions": next_actions,
    }


def _split_paragraphs(body: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    return paragraphs or [body.strip()]


def _revise_paragraph(original: str, instruction: str) -> str:
    sentence = instruction.strip().rstrip(".")
    return f"{original}\n문체를 유지한 보강: {sentence}. 감정과 단서가 과장되지 않도록 기존 장면의 호흡에 맞춘다."


def _agent_context_for_workspace(workspace: StoryWorkspace, bundle: WorkspaceBundle, manuscript: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "project": workspace.project.model_dump(),
        "ontology": {
            "entities": [_entity_payload(entity) for entity in workspace.entities.values()],
            "relations": [_relation_payload(relation, workspace) for relation in workspace.relations.values()],
            "knowledge_facts": [_knowledge_payload(fact, workspace) for fact in workspace.knowledge_facts.values()],
            "events": [_event_payload(event, workspace) for event in workspace.events.values()],
        },
        "writings": [
            {
                "id": str(writing.get("id", "")),
                "episode": writing.get("episode") or writing.get("chapter"),
                "title": str(writing.get("title", "")),
                "summary": _summarize_text(str(writing.get("body", ""))),
                "ontology_changes": writing.get("ontology_changes") or [],
            }
            for writing in bundle.writings
        ],
        "approved_updates": [
            {key: candidate.get(key) for key in ("change_type", "target_type", "target_name", "description")}
            for candidate in ontology_candidates_for_bundle(bundle.id, bundle, include_decided=True)
            if candidate.get("status") == "approved"
        ],
        "manuscript": manuscript or {},
    }


def _normalize_agent_ontology_candidates(
    workspace_id: str,
    raw_candidates: list[Any],
    *,
    source: str,
    title: str,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    allowed_types = {"Entity", "Relation", "State", "Event", "Knowledge", "Scene", "Constraint", "Time", "엔티티", "관계", "상태", "사건", "지식", "장면", "제약", "시간"}
    for raw in raw_candidates:
        if not isinstance(raw, dict):
            continue
        target_type = str(raw.get("target_type") or raw.get("kind") or "").strip()
        target_name = str(raw.get("target_name") or raw.get("target") or "").strip()
        description = str(raw.get("description") or raw.get("detail") or "").strip()
        change_type = str(raw.get("change_type") or raw.get("action") or "추가").strip() or "추가"
        if not target_type or not target_name:
            continue
        if target_type not in allowed_types:
            continue
        if target_type == "메모":
            continue
        candidates.append(
            {
                "id": _unique_candidate_id(workspace_id, source, target_name),
                "status": "pending",
                "change_type": change_type,
                "target_type": _normalize_candidate_type(target_type),
                "target_name": target_name,
                "description": description or "설정 Agent 응답에서 분리한 후보입니다.",
                "title": title,
                "source": source,
            }
        )
    return candidates


def _normalize_candidate_type(target_type: str) -> str:
    mapping = {
        "Entity": "설정",
        "Relation": "관계",
        "State": "상태",
        "Event": "사건",
        "Knowledge": "지식",
        "Scene": "장면",
        "Constraint": "제약",
        "Time": "시간",
    }
    return mapping.get(target_type, target_type)


def _unique_candidate_id(workspace_id: str, source: str, target_name: str) -> str:
    slug = re.sub(r"[^0-9A-Za-z가-힣]+", "_", target_name).strip("_")[:36] or "candidate"
    return f"candidate_{source}_{workspace_id}_{slug}"


def _add_custom_ontology_candidates(workspace_id: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Store candidates and return them with their stored ids.

    Ids derive from source + target name, so a later candidate for the same target
    with different content gets a versioned id instead of being dropped.
    """
    additions = _CUSTOM_ONTOLOGY_CANDIDATES.setdefault(workspace_id, [])
    by_id = {str(item.get("id")): item for item in additions}
    stored: list[dict[str, Any]] = []
    for candidate in candidates:
        base_id = str(candidate["id"])
        candidate_id = base_id
        version = 2
        while candidate_id in by_id and not _same_candidate_content(by_id[candidate_id], candidate):
            candidate_id = f"{base_id}_v{version}"
            version += 1
        if candidate_id in by_id:
            stored.append(by_id[candidate_id])
            continue
        entry = {**candidate, "id": candidate_id}
        additions.append(entry)
        by_id[candidate_id] = entry
        stored.append(entry)
    _save_custom_workspaces()
    return stored


def _same_candidate_content(left: dict[str, Any], right: dict[str, Any]) -> bool:
    keys = ("change_type", "target_type", "target_name", "description")
    return all(str(left.get(key) or "") == str(right.get(key) or "") for key in keys)


def _ontology_agent_answer(prompt: str, context: dict[str, Any], candidates: list[dict[str, Any]]) -> str:
    entity_count = len(context["ontology"]["entities"])
    relation_count = len(context["ontology"]["relations"])
    candidate_names = ", ".join(candidate["target_name"] for candidate in candidates)
    return f"전체 설정(설정 {entity_count}개, 관계 {relation_count}개)과 최근 원고 맥락을 함께 확인했습니다. 요청은 기존 사실과 충돌하지 않도록 후보로만 분리했습니다. 후보: {candidate_names}."


def _paragraph_conflict_issues(body: str, workspace: StoryWorkspace, writing: dict[str, Any]) -> list[dict[str, Any]]:
    impact = _impact_for_text(body, workspace)
    issues: list[dict[str, Any]] = []
    if not impact["referenced_entities"]:
        issues.append({"level": "warning", "label": "등장 설정 없음", "detail": "수정 문단이 현재 설정의 인물/장소를 거의 참조하지 않습니다."})
    scene_id = str(writing.get("scene_id") or "")
    if scene_id in workspace.scenes:
        for issue in workspace.validate_scene(scene_id):
            issues.append({"level": "warning", "label": ISSUE_KOREAN.get(str(issue.get("code")), str(issue.get("code"))), "detail": str(issue.get("entity_id") or issue)})
    return issues


def generate_next_episode(workspace_id: str, request: NextEpisodeRequest, *, codex_service: Any | None = None) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    bundle = registry[workspace_id]
    workspace = bundle.workspace
    writings = sorted(bundle.writings, key=lambda item: int(item.get("episode") or item.get("chapter") or 0))
    current = next((writing for writing in writings if str(writing.get("id")) == str(request.writing_id or "")), None)
    if current is None:
        current = writings[-1] if writings else None
    if current is None:
        raise KeyError("writing")
    writing_id = str(current.get("id") or "")
    context = _current_writing_context(workspace, bundle, current, request)
    agent_request = {
        "workspace_id": workspace_id,
        "writing_id": writing_id,
        "episode_goal": request.episode_goal,
        "tone": request.tone,
    }
    if codex_service is not None and hasattr(codex_service, "generate_current_writing"):
        agent_payload = codex_service.generate_current_writing(agent_request, context=context)
        draft_body = str(agent_payload.get("body") or agent_payload.get("draft") or "").strip()
        title = str(agent_payload.get("title") or current.get("title") or "현재 화 원고")
        ontology_changes = agent_payload.get("ontology_changes") or []
    else:
        draft_body = _current_writing_body(workspace, current, request, context)
        title = str(current.get("title") or "현재 화 원고")
        ontology_changes = [
            {"change_type": "수정", "target_type": "관계", "target_name": context["relationship_focus"], "description": "현재 화 원고에서 강화하거나 재평가할 관계입니다."},
        ]
    if not draft_body:
        draft_body = _current_writing_body(workspace, current, request, context)
    _retire_episode_candidates(workspace_id, bundle, writing_id, revision=int(current.get("revision") or 1))
    applied = update_writing(
        workspace_id,
        writing_id,
        UpdateWritingRequest(
            title=title,
            body=draft_body,
            change_note=f"현재 화 AI 이어쓰기: {request.episode_goal}",
        ),
    )
    override = _CUSTOM_WRITING_OVERRIDES.setdefault(workspace_id, {}).get(writing_id)
    if override is not None:
        override["ontology_changes"] = [_normalize_change(change) for change in ontology_changes if isinstance(change, dict)]
        _save_custom_workspaces()
        applied["writing"] = _writing_payload(override, workspace)
    return {
        "workspace_id": workspace_id,
        "writing": applied["writing"],
        "loop_context": context,
    }


def _retire_episode_candidates(workspace_id: str, bundle: WorkspaceBundle, writing_id: str, *, revision: int) -> None:
    """Before an episode's change list is replaced, drop decisions keyed by list position.

    Episode candidate ids are positional, so a new list would otherwise inherit old
    decisions. Already-approved changes are kept as standalone approved candidates.
    """
    decisions = _CUSTOM_ONTOLOGY_DECISIONS.get(workspace_id, {})
    positional_prefix = f"candidate_{writing_id}_"
    kept: list[dict[str, Any]] = []
    for candidate in ontology_candidates_for_bundle(workspace_id, bundle, include_decided=True):
        # Stored candidates (archived approvals, AI suggestions) have stable ids; leave their decisions alone.
        if not candidate["id"].startswith(positional_prefix) or candidate["id"] not in decisions:
            continue
        if decisions.pop(candidate["id"]) == "approved":
            kept.append(
                {
                    **candidate,
                    # The revision keeps approvals from successive rewrites of the same target apart.
                    "id": _unique_candidate_id(workspace_id, f"approved_{writing_id}_r{revision}", str(candidate.get("target_name") or "")),
                    "status": "approved",
                    "source": "approved_episode_change",
                }
            )
    if kept:
        _add_custom_ontology_candidates(workspace_id, kept)
    else:
        _save_custom_workspaces()


def _normalize_change(change: dict[str, Any]) -> dict[str, str]:
    return {
        "change_type": str(change.get("change_type") or "수정"),
        "target_type": str(change.get("target_type") or "설정"),
        "target_name": str(change.get("target_name") or "현재 화 변화"),
        "description": str(change.get("description") or "현재 화 AI 이어쓰기에서 감지한 변화입니다."),
    }


def _current_writing_context(workspace: StoryWorkspace, bundle: WorkspaceBundle, current: dict[str, Any], request: NextEpisodeRequest) -> dict[str, Any]:
    context = _agent_context_for_workspace(workspace, bundle, manuscript=current)
    current_episode = int(current.get("episode") or current.get("chapter") or 0)
    unresolved_hooks = _unresolved_hooks(workspace, bundle.writings, request.episode_goal)
    relation = next(iter(workspace.relations.values()), None)
    relationship_focus = "관계 후보"
    if relation:
        subject = workspace.entities.get(relation.subject_id)
        obj = workspace.entities.get(relation.object_id)
        relationship_focus = f"{subject.name if subject else relation.subject_id} → {PREDICATE_KOREAN.get(relation.predicate, relation.predicate)} → {obj.name if obj else relation.object_id}"
    context.update(
        {
            "mode": "현재 화 이어쓰기",
            "current_episode": current_episode,
            "current_writing_id": str(current.get("id") or ""),
            "current_title": str(current.get("title") or ""),
            "current_body": str(current.get("body") or ""),
            "current_ontology_state": f"설정 {len(workspace.entities)}개 · 관계 {len(workspace.relations)}개 · 지식 {len(workspace.knowledge_facts)}개",
            "unresolved_hooks": unresolved_hooks,
            "ontology_focus": [entity.name for entity in list(workspace.entities.values())[:5]],
            "relationship_focus": relationship_focus,
            "episode_goal": request.episode_goal,
            "tone": request.tone,
            "previous_episode": current_episode,
        }
    )
    return context


def _current_writing_body(workspace: StoryWorkspace, current: dict[str, Any], request: NextEpisodeRequest, context: dict[str, Any]) -> str:
    original = str(current.get("body") or "").rstrip()
    characters = [entity.name for entity in workspace.entities.values() if entity.entity_type == "character"]
    protagonist = characters[0] if characters else "주인공"
    partner = characters[1] if len(characters) > 1 else protagonist
    hook = context["unresolved_hooks"][0] if context.get("unresolved_hooks") else request.episode_goal
    return "\n".join(
        [
            original,
            "",
            f"{protagonist}은(는) 현재 화의 흐름 안에서 {request.episode_goal}라는 목표를 다시 붙잡았다.",
            f"{partner}의 반응은 {hook} 단서와 맞물리며, 이미 공개된 설정과 충돌하지 않는 선에서 긴장을 키운다.",
            f"문체는 {request.tone}을 유지하고, 새 설정은 확정하지 않고 원고 안의 단서로만 남긴다.",
        ]
    )


def _next_episode_context(workspace: StoryWorkspace, writings: list[dict[str, Any]], request: NextEpisodeRequest) -> dict[str, Any]:
    previous = writings[-1] if writings else {}
    previous_episode = int(previous.get("episode") or previous.get("chapter") or 0)
    unresolved_hooks = _unresolved_hooks(workspace, writings, request.episode_goal)
    ontology_focus = [entity.name for entity in list(workspace.entities.values())[:5]]
    relation = next(iter(workspace.relations.values()), None)
    relationship_focus = "관계 후보"
    if relation:
        subject = workspace.entities.get(relation.subject_id)
        obj = workspace.entities.get(relation.object_id)
        relationship_focus = f"{subject.name if subject else relation.subject_id} → {PREDICATE_KOREAN.get(relation.predicate, relation.predicate)} → {obj.name if obj else relation.object_id}"
    return {
        "previous_episode": previous_episode,
        "previous_summary": _summarize_text(str(previous.get("body", ""))),
        "current_ontology_state": f"설정 {len(workspace.entities)}개 · 관계 {len(workspace.relations)}개 · 지식 {len(workspace.knowledge_facts)}개",
        "unresolved_hooks": unresolved_hooks,
        "ontology_focus": ontology_focus,
        "relationship_focus": relationship_focus,
        "suggested_scene_id": previous.get("scene_id") or next(iter(workspace.scenes), "scene_opening"),
        "episode_goal": request.episode_goal,
        "tone": request.tone,
    }


def _unresolved_hooks(workspace: StoryWorkspace, writings: list[dict[str, Any]], episode_goal: str) -> list[str]:
    hooks: list[str] = []
    for writing in writings[-2:]:
        for change in writing.get("ontology_changes") or []:
            name = str(change.get("target_name") or "").strip()
            description = str(change.get("description") or "").strip()
            if name:
                hooks.append(name)
            elif description:
                hooks.append(description[:32])
    if not hooks:
        hooks = [fact.fact for fact in list(workspace.knowledge_facts.values())[:3]]
    if episode_goal:
        hooks.insert(0, episode_goal)
    seen: set[str] = set()
    unique: list[str] = []
    for hook in hooks:
        if hook not in seen:
            seen.add(hook)
            unique.append(hook)
    return unique[:5]


def _next_episode_body(workspace: StoryWorkspace, previous: dict[str, Any], request: NextEpisodeRequest, context: dict[str, Any]) -> str:
    characters = [entity.name for entity in workspace.entities.values() if entity.entity_type == "character"]
    places = [entity.name for entity in workspace.entities.values() if entity.entity_type == "place"]
    lead = characters[0] if characters else "주인공"
    partner = characters[1] if len(characters) > 1 else "상대 인물"
    place = places[0] if places else "새 무대"
    hook = context["unresolved_hooks"][0] if context["unresolved_hooks"] else request.episode_goal
    return "\n".join([
        f"{lead}은(는) {place}에서 이전 화의 단서가 아직 끝나지 않았음을 확인했다.",
        f"이번 화 목표는 {request.episode_goal}이다. {partner}은(는) 침묵을 유지하지만, {hook} 때문에 더 이상 물러설 수 없다.",
        f"{request.tone}을 유지하며 장면은 대화, 추적, 짧은 반전의 순서로 전개된다.",
        f"마지막 문단에서는 {context['relationship_focus']}이(가) 다음 갈등으로 이어지도록 새 단서를 남긴다.",
    ])


def _summarize_text(text: str, limit: int = 90) -> str:
    collapsed = re.sub(r"\s+", " ", text).strip()
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[:limit].rstrip() + "…"


def decide_ontology_candidate(workspace_id: str, candidate_id: str, status: str) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    if status not in {"approved", "rejected", "pending"}:
        raise ValueError(status)
    # "pending" reopens a decided candidate, so look among decided ones too.
    candidates = ontology_candidates_for_bundle(workspace_id, registry[workspace_id], include_decided=status == "pending")
    if not any(candidate["id"] == candidate_id for candidate in candidates):
        raise KeyError(candidate_id)
    _CUSTOM_ONTOLOGY_DECISIONS.setdefault(workspace_id, {})[candidate_id] = status
    _save_custom_workspaces()
    refreshed = ontology_candidates_for_bundle(workspace_id, registry[workspace_id], include_decided=True)
    candidate = next(item for item in refreshed if item["id"] == candidate_id)
    return {"workspace_id": workspace_id, "candidate": candidate}


def story_hooks_for_bundle(workspace_id: str, bundle: WorkspaceBundle, *, writings: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    writing_payloads = writings if writings is not None else [_writing_payload(writing, bundle.workspace) for writing in bundle.writings]
    hooks = [_enrich_story_hook(hook, writing_payloads) for hook in _base_story_hooks(workspace_id, bundle)]
    overrides = _CUSTOM_STORY_HOOK_OVERRIDES.get(workspace_id, {})
    result: list[dict[str, Any]] = []
    for hook in hooks:
        merged = {**hook, **overrides.get(str(hook.get("id")), {})}
        merged["status_label"] = STORY_HOOK_STATUS_LABELS.get(str(merged.get("status") or "open"), "미회수")
        merged["next_actions"] = _story_hook_next_actions(merged)
        result.append(merged)
    status_order = {"open": 0, "active": 1, "resolved": 2, "dropped": 3}
    return sorted(result, key=lambda item: (status_order.get(str(item.get("status")), 9), item.get("introduced_in") or 999, str(item.get("title") or "")))


def update_story_hook(workspace_id: str, hook_id: str, request: StoryHookUpdateRequest) -> dict[str, Any]:
    registry = build_workspace_registry()
    if workspace_id not in registry:
        raise KeyError(workspace_id)
    status = request.status.strip()
    if status not in STORY_HOOK_STATUS_LABELS:
        raise KeyError(status)
    hooks = story_hooks_for_bundle(workspace_id, registry[workspace_id])
    existing = next((hook for hook in hooks if hook.get("id") == hook_id), None)
    if existing is None:
        raise KeyError(hook_id)
    override = {
        "status": status,
        "note": request.note.strip(),
        "updated_at": _utc_now_iso(),
    }
    _CUSTOM_STORY_HOOK_OVERRIDES.setdefault(workspace_id, {})[hook_id] = override
    _save_custom_workspaces()
    updated = next(hook for hook in story_hooks_for_bundle(workspace_id, build_workspace_registry()[workspace_id]) if hook.get("id") == hook_id)
    return {"workspace_id": workspace_id, "story_hook": updated}


def _base_story_hooks(workspace_id: str, bundle: WorkspaceBundle) -> list[dict[str, Any]]:
    if workspace_id == "royal-mystery":
        return [
            {
                "id": "hook_royal_letter_sender",
                "title": "익명 편지의 발신자",
                "description": "왕의 독살을 알린 편지를 누가, 왜 보냈는지 아직 밝혀지지 않았습니다.",
                "status": "open",
                "introduced_in": 1,
                "planned_resolution_in": 4,
                "related_entities": ["아린", "시온", "북부파"],
                "keywords": ["익명 편지", "편지", "독살"],
            },
            {
                "id": "hook_royal_sion_silence",
                "title": "시온이 침묵한 이유",
                "description": "시온은 독살 정황을 알고도 숨기고 있으며, 이 침묵의 대가가 다음 갈등으로 이어집니다.",
                "status": "active",
                "introduced_in": 2,
                "planned_resolution_in": 5,
                "related_entities": ["시온", "아린"],
                "keywords": ["시온", "침묵", "숨긴"],
            },
            {
                "id": "hook_royal_northern_messenger",
                "title": "북부파 밀사의 행방",
                "description": "성문 밖으로 사라진 밀사가 어느 세력에게 정보를 넘기는지 추적해야 합니다.",
                "status": "open",
                "introduced_in": 2,
                "planned_resolution_in": 3,
                "related_entities": ["북부파", "아린"],
                "keywords": ["북부파", "밀사", "성문"],
            },
        ]
    if workspace_id == "star-archive":
        return [
            {
                "id": "hook_star_deleted_record",
                "title": "삭제된 항성 기록의 원본",
                "description": "누가 원본 기록을 지웠고 어디에 백업했는지 아직 남은 질문입니다.",
                "status": "open",
                "introduced_in": 1,
                "planned_resolution_in": 4,
                "related_entities": ["린", "오르트 의회", "기록 보관소"],
                "keywords": ["항성 기록", "삭제", "기록"],
            },
            {
                "id": "hook_star_noa_order",
                "title": "노아의 비밀 명령",
                "description": "노아가 린을 보호하는지 감시하는지 독자가 판단해야 하는 복선입니다.",
                "status": "active",
                "introduced_in": 2,
                "planned_resolution_in": 5,
                "related_entities": ["노아", "린", "오르트 의회"],
                "keywords": ["노아", "명령", "감시"],
            },
        ]
    hooks: list[dict[str, Any]] = []
    for writing in bundle.writings:
        for index, change in enumerate(writing.get("ontology_changes") or [], start=1):
            target_name = str(change.get("target_name") or "").strip()
            if change.get("target_type") in {"후킹", "떡밥", "복선"} or "후킹" in str(change.get("description") or ""):
                hooks.append(
                    {
                        "id": f"hook_{writing.get('id')}_{index}",
                        "title": target_name or "첫 사건의 의문",
                        "description": str(change.get("description") or target_name),
                        "status": "open",
                        "introduced_in": writing.get("episode") or writing.get("chapter") or 1,
                        "planned_resolution_in": None,
                        "related_entities": [],
                        "keywords": [target_name] if target_name else [],
                    }
                )
    return hooks


def _enrich_story_hook(hook: dict[str, Any], writings: list[dict[str, Any]]) -> dict[str, Any]:
    keywords = [str(keyword) for keyword in hook.get("keywords") or [] if str(keyword).strip()]
    related_writings = []
    for writing in writings:
        haystack = " ".join(
            [
                str(writing.get("title") or ""),
                str(writing.get("body") or ""),
                " ".join(str(change.get("target_name") or "") for change in writing.get("ontology_changes") or []),
                " ".join(str(change.get("description") or "") for change in writing.get("ontology_changes") or []),
            ]
        )
        if any(keyword and keyword in haystack for keyword in keywords):
            related_writings.append({"id": writing.get("id"), "episode": writing.get("episode"), "title": writing.get("title")})
    return {
        **hook,
        "status_label": STORY_HOOK_STATUS_LABELS.get(str(hook.get("status") or "open"), "미회수"),
        "related_writings": related_writings,
        "next_actions": _story_hook_next_actions(hook),
    }


def _story_hook_next_actions(hook: dict[str, Any]) -> list[str]:
    status = str(hook.get("status") or "open")
    planned = hook.get("planned_resolution_in")
    if status == "resolved":
        return ["회수된 단서가 이후 화에서 반복 설명되지 않는지 확인"]
    if status == "dropped":
        return ["폐기한 단서가 원고에 남아 독자를 헷갈리게 하지 않는지 정리"]
    actions = ["현재 화에 이 단서를 계속 살릴지 결정"]
    if planned:
        actions.append(f"{planned}화 전후에 회수 장면 또는 반전 장면 배치")
    if status == "active":
        actions.append("이번 화에서 독자가 알아차릴 수 있는 작은 증거 한 줄 추가")
    return actions



def ontology_candidates_for_bundle(workspace_id: str, bundle: WorkspaceBundle, *, include_decided: bool = False) -> list[dict[str, Any]]:
    decisions = _CUSTOM_ONTOLOGY_DECISIONS.get(workspace_id, {})
    candidates: list[dict[str, Any]] = []
    for writing in bundle.writings:
        for index, change in enumerate(writing.get("ontology_changes") or [], start=1):
            candidate_id = f"candidate_{writing.get('id')}_{index}"
            candidate = {
                    "id": candidate_id,
                    "writing_id": writing.get("id"),
                    "episode": writing.get("episode") or writing.get("chapter"),
                    "title": writing.get("title", ""),
                    "status": decisions.get(candidate_id, "pending"),
                    "change_type": change.get("change_type", "추가"),
                    "target_type": change.get("target_type", "후보"),
                    "target_name": change.get("target_name", "이름 없는 후보"),
                    "description": change.get("description", ""),
                }
            if include_decided or candidate["status"] == "pending":
                candidates.append(candidate)
    for candidate in _CUSTOM_ONTOLOGY_CANDIDATES.get(workspace_id, []):
        if candidate.get("source") == "ontology_agent_chat" and candidate.get("target_type") == "메모":
            continue
        candidate_id = str(candidate.get("id") or "")
        enriched = {**candidate, "status": decisions.get(candidate_id, str(candidate.get("status") or "pending"))}
        if include_decided or enriched["status"] == "pending":
            candidates.append(enriched)
    return candidates


def _legacy_workspace_path() -> Path | None:
    """The single-user data file (used when login is off)."""
    return storage.legacy_workspace_path()


def data_dir() -> Path | None:
    return storage.data_dir()


def _current_owner() -> str:
    user_id = _CURRENT_USER_ID.get()
    return storage.SINGLE_USER if user_id is None else user_id


def _load_custom_workspaces() -> None:
    store = _current_store()
    db_path = storage.database_path()
    key = (db_path, _current_owner())
    # Read the saved data once per store. After that memory is the source of truth (this process
    # is the only writer), so a later read can never overwrite an update with older data.
    with _SAVE_LOCK:
        if key == store.loaded_path:
            return
        store.workspaces.clear()
        store.writing_overrides.clear()
        store.writing_additions.clear()
        store.ontology_decisions.clear()
        store.ontology_candidates.clear()
        store.story_hook_overrides.clear()
        store.hidden_workspaces.clear()
        store.hidden_writings.clear()
        store.loaded_path = key
        payload = storage.load_payload(_current_owner()) if db_path else None
        if payload:
            _read_store(payload, store)


def _read_store(payload: dict[str, Any], store: _UserStore) -> None:
    store.hidden_workspaces.extend(str(item) for item in payload.get("hidden_workspaces", []) if isinstance(item, str))
    for workspace_id, hidden in payload.get("hidden_writings", {}).items():
        if isinstance(hidden, list):
            store.hidden_writings[str(workspace_id)] = [str(item) for item in hidden if isinstance(item, str)]
    for workspace_id, overrides in payload.get("writing_overrides", {}).items():
        if isinstance(overrides, dict):
            store.writing_overrides[str(workspace_id)] = {
                str(writing_id): writing
                for writing_id, writing in overrides.items()
                if isinstance(writing, dict)
            }
    for workspace_id, additions in payload.get("writing_additions", {}).items():
        if isinstance(additions, list):
            store.writing_additions[str(workspace_id)] = [item for item in additions if isinstance(item, dict)]
    for workspace_id, decisions in payload.get("ontology_decisions", {}).items():
        if isinstance(decisions, dict):
            store.ontology_decisions[str(workspace_id)] = {
                str(candidate_id): str(status)
                for candidate_id, status in decisions.items()
                if str(status) in {"approved", "rejected", "pending"}
            }
    for workspace_id, candidates in payload.get("ontology_candidates", {}).items():
        if isinstance(candidates, list):
            store.ontology_candidates[str(workspace_id)] = [item for item in candidates if isinstance(item, dict)]
    for workspace_id, overrides in payload.get("story_hook_overrides", {}).items():
        if isinstance(overrides, dict):
            store.story_hook_overrides[str(workspace_id)] = {
                str(hook_id): override
                for hook_id, override in overrides.items()
                if isinstance(override, dict)
            }
    for item in payload.get("workspaces", []):
        workspace_id = str(item.get("id") or "").strip()
        if not workspace_id or workspace_id in store.workspaces:
            continue
        try:
            workspace = StoryWorkspace.model_validate(item.get("workspace", {}))
        except Exception:
            continue
        writings = item.get("writings") if isinstance(item.get("writings"), list) else []
        store.workspaces[workspace_id] = WorkspaceBundle(id=workspace_id, workspace=workspace, writings=writings)


def _save_custom_workspaces() -> None:
    if not storage.database_path():
        return
    # Saves from concurrent requests are serialized, so each writes the latest in-memory state.
    with _SAVE_LOCK:
        storage.save_payload(_current_owner(), _store_payload(_current_store()))


_SAVE_LOCK = threading.Lock()


def _store_payload(store: _UserStore) -> dict[str, Any]:
    return {
        "workspaces": [
            {
                "id": bundle.id,
                "workspace": bundle.workspace.model_dump(mode="json"),
                "writings": bundle.writings,
            }
            for bundle in store.workspaces.values()
        ],
        "writing_overrides": store.writing_overrides,
        "writing_additions": store.writing_additions,
        "ontology_decisions": store.ontology_decisions,
        "ontology_candidates": store.ontology_candidates,
        "story_hook_overrides": store.story_hook_overrides,
        "hidden_workspaces": store.hidden_workspaces,
        "hidden_writings": store.hidden_writings,
    }


def _apply_writing_overrides(registry: dict[str, WorkspaceBundle]) -> None:
    workspace_ids = set(_CUSTOM_WRITING_OVERRIDES) | set(_CUSTOM_WRITING_ADDITIONS)
    for workspace_id in workspace_ids:
        bundle = registry.get(workspace_id)
        if not bundle:
            continue
        by_id = {str(writing.get("id")): dict(writing) for writing in bundle.writings}
        # Additions first so that later saves (overrides) of an added episode win.
        for addition in _CUSTOM_WRITING_ADDITIONS.get(workspace_id, []):
            addition_id = str(addition.get("id") or "")
            if addition_id and addition_id not in by_id:
                by_id[addition_id] = dict(addition)
        for writing_id, override in _CUSTOM_WRITING_OVERRIDES.get(workspace_id, {}).items():
            if writing_id in by_id:
                merged = {**by_id[writing_id], **override}
                # Saved copies may carry a stale scene link from older demo data.
                if merged.get("scene_id") not in bundle.workspace.scenes and by_id[writing_id].get("scene_id") in bundle.workspace.scenes:
                    merged["scene_id"] = by_id[writing_id]["scene_id"]
                by_id[writing_id] = merged
        bundle.writings[:] = list(by_id.values())


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _workspace_from_request(workspace_id: str, request: CreateWorkspaceRequest) -> StoryWorkspace:
    characters = [_character_from_text(index, text) for index, text in enumerate(request.characters[:4], start=1)]
    if not characters:
        characters = [Character(id="char_protagonist", name="주인공", summary="새 세계관의 중심 인물", desires=["첫 사건의 진실 확인"])]
    factions = [_faction_from_text(index, text) for index, text in enumerate(request.factions[:3], start=1)]
    places = [_place_from_text(index, text) for index, text in enumerate(request.places[:3], start=1)]
    if not places:
        places = [Place(id="place_opening", name="첫 무대", summary="첫 장면이 시작되는 장소", region="미정")]
    entities = [*characters, *factions, *places]
    relations: list[Relation] = []
    if len(characters) >= 2:
        relations.append(Relation(id="rel_core_01", subject_id=characters[0].id, predicate="distrusts", object_id=characters[1].id, span=TimelineSpan(start_chapter=1), visibility="private", intensity=0.6))
    if factions:
        relations.append(Relation(id="rel_affiliation_01", subject_id=characters[0].id, predicate="investigates", object_id=factions[0].id, span=TimelineSpan(start_chapter=1), visibility="public"))
    knowledge = [
        KnowledgeFact(id=f"know_initial_{index:02d}", knower_id=characters[0].id, fact=text, span=TimelineSpan(start_chapter=1), certainty=0.6, source="workspace_seed")
        for index, text in enumerate((request.initial_knowledge or request.plot_hooks or [request.premise])[:4], start=1)
    ]
    scene = Scene(
        id="scene_opening",
        chapter=1,
        pov_character_id=characters[0].id,
        location_id=places[0].id,
        participant_ids=[character.id for character in characters[:2]],
        goal=(request.opening_scenes or ["첫 사건을 통해 세계관의 핵심 질문을 드러낸다."])[0],
        conflict=(request.core_relations or request.plot_hooks or ["겉으로 드러난 질서와 숨은 진실이 충돌한다."])[0],
        revealed_facts=[knowledge[0].fact] if knowledge else [],
    )
    return StoryWorkspace(
        project=StoryProject(name=request.name, premise=request.premise, genre=request.genre, focus=request.focus),
        entities=entities,
        relations=relations,
        knowledge_facts=knowledge,
        events=[],
        scenes=[scene],
    )


def _unique_workspace_id(name: str) -> str:
    base = re.sub(r"[^a-z0-9가-힣]+", "-", name.lower()).strip("-") or "workspace"
    base = base[:40].strip("-") or "workspace"
    existing = set(build_workspace_registry()) | set(_CUSTOM_WORKSPACES)
    if base not in existing:
        return base
    suffix = 2
    while f"{base}-{suffix}" in existing:
        suffix += 1
    return f"{base}-{suffix}"


def _split_name_summary(text: str) -> tuple[str, str]:
    if ":" in text:
        name, summary = text.split(":", 1)
    elif "：" in text:
        name, summary = text.split("：", 1)
    else:
        name, summary = text, text
    return name.strip() or "미정", summary.strip() or text.strip()


def _character_from_text(index: int, text: str) -> Character:
    name, summary = _split_name_summary(text)
    return Character(id=f"char_custom_{index:02d}", name=name, summary=summary, desires=["핵심 사건 해결" if index == 1 else "자기 목적 달성"])


def _faction_from_text(index: int, text: str) -> Faction:
    name, summary = _split_name_summary(text)
    return Faction(id=f"faction_custom_{index:02d}", name=name, summary=summary, ideology=summary)


def _place_from_text(index: int, text: str) -> Place:
    name, summary = _split_name_summary(text)
    return Place(id=f"place_custom_{index:02d}", name=name, summary=summary, region="초기 무대")


def _episode_title_from_request(request: CreateWorkspaceRequest) -> str:
    if request.opening_scenes:
        return request.opening_scenes[0][:24]
    if request.plot_hooks:
        return request.plot_hooks[0][:24]
    return "첫 균열"


def _opening_body_from_request(request: CreateWorkspaceRequest) -> str:
    character = _split_name_summary(request.characters[0])[0] if request.characters else "주인공"
    place = _split_name_summary(request.places[0])[0] if request.places else "첫 무대"
    hook = (request.plot_hooks or request.initial_knowledge or [request.premise])[0]
    return f"{character}은(는) {place}에서 이상한 단서를 발견했다. {hook} 이 사실은 아직 모두에게 공개되지 않았지만, 첫 사건은 이미 세계의 규칙을 흔들기 시작했다."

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
    versions = writing.get("versions") if isinstance(writing.get("versions"), list) else []
    return {
        **writing,
        "episode": int(writing.get("episode") or writing.get("chapter") or 0),
        "revision": int(writing.get("revision") or len(versions) + 1),
        "versions": versions,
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
        "summary": f"설정 {len(referenced_entities)}개, 관계 변화 {len(relation_changes)}개, 지식 변화 {len(knowledge_changes)}개 감지",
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


def _graph_payload(workspace: StoryWorkspace, approved_candidates: list[dict[str, Any]] | None = None) -> dict[str, Any]:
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

    for candidate in approved_candidates or []:
        node_id = f"approved_{candidate['id']}"
        nodes.append(
            {
                "id": node_id,
                "name": candidate["target_name"],
                "type": "knowledge",
                "type_label": "승인 후보",
                "summary": candidate.get("description", ""),
                "degree": 1,
                "span": _span_payload(TimelineSpan(start_chapter=int(candidate.get("episode") or 0))),
                "span_label": _span_label(TimelineSpan(start_chapter=int(candidate.get("episode") or 0))),
                "candidate_id": candidate["id"],
                "candidate_status": "approved",
            }
        )
        if entity_nodes:
            edges.append(
                {
                    "id": f"edge_{candidate['id']}",
                    "kind": "candidate",
                    "subject_id": entity_nodes[0].id,
                    "subject_name": entity_nodes[0].name,
                    "predicate": "approved_candidate",
                    "predicate_label": "승인 후보",
                    "label": "승인 후보",
                    "object_id": node_id,
                    "object_name": candidate["target_name"],
                    "span": _span_payload(TimelineSpan(start_chapter=int(candidate.get("episode") or 0))),
                    "span_label": _span_label(TimelineSpan(start_chapter=int(candidate.get("episode") or 0))),
                    "candidate_id": candidate["id"],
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


def _graph_counts_after_candidate(base_graph: dict[str, Any], change: dict[str, Any]) -> dict[str, int]:
    node_count = len(base_graph.get("nodes", []))
    edge_count = len(base_graph.get("edges", []))
    change_type = change.get("change_type", "추가")
    if change_type == "삭제":
        return {"node_count": max(0, node_count - 1), "edge_count": edge_count}
    if change.get("target_type") == "관계" or "→" in str(change.get("target_name", "")):
        return {"node_count": node_count, "edge_count": edge_count + 1}
    return {"node_count": node_count + 1, "edge_count": edge_count}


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
