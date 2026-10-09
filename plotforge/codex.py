from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field, model_validator

from plotforge.ontology import Scene, StoryWorkspace

FALLBACK_MODELS = ["gpt-5.5", "gpt-5.4", "gpt-5.4-mini", "gpt-5.3-codex", "gpt-5.2"]


class CodexStatus(BaseModel):
    connected: bool
    provider: str = "openai-codex"
    source: str = ""
    base_url: str | None = None
    default_model: str | None = None
    available_models: list[str] = Field(default_factory=list)
    auth_mode: str | None = None
    error: str | None = None


class GeneratedSetting(BaseModel):
    title: str
    premise: str
    world_rules: list[str] = Field(default_factory=list)
    factions: list[str] = Field(default_factory=list)
    places: list[str] = Field(default_factory=list)
    plot_hooks: list[str] = Field(default_factory=list)


class GeneratedScene(BaseModel):
    title: str
    summary: str
    draft: str
    continuity_notes: list[str] = Field(default_factory=list)
    suggested_revealed_facts: list[str] = Field(default_factory=list)


class ScenePlan(BaseModel):
    objective: str
    beats: list[str] = Field(default_factory=list)
    must_include: list[str] = Field(default_factory=list)
    continuity_watchouts: list[str] = Field(default_factory=list)


class SceneReview(BaseModel):
    verdict: str
    strengths: list[str] = Field(default_factory=list)
    revision_notes: list[str] = Field(default_factory=list)
    validation_issues: list[dict[str, str | int]] = Field(default_factory=list)


class MarketWritingWorkflowRequest(BaseModel):
    workspace_id: str = Field(default="royal-mystery", min_length=1)
    episode_id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    model: str | None = None


class MarketResearchMetadata(BaseModel):
    target_readers: list[str] = Field(default_factory=list)
    comparable_patterns: list[str] = Field(default_factory=list)
    reader_promises: list[str] = Field(default_factory=list)
    avoid_cliches: list[str] = Field(default_factory=list)
    positioning: str


class WritingStrategy(BaseModel):
    episode_goal: str
    hook: str
    ontology_focus: list[str] = Field(default_factory=list)
    beats: list[str] = Field(default_factory=list)


class EditorialUpdate(BaseModel):
    revision_direction: str
    ontology_changes: list[dict[str, str]] = Field(default_factory=list)
    line_edits: list[str] = Field(default_factory=list)
    validation_issues: list[dict[str, str | int]] = Field(default_factory=list)


CodexSettingDraft = GeneratedSetting
CodexSceneDraft = GeneratedScene



class WorkspaceBlueprint(BaseModel):
    title: str
    premise: str
    genre: str
    focus: str
    characters: list[str] = Field(default_factory=list)
    factions: list[str] = Field(default_factory=list)
    places: list[str] = Field(default_factory=list)
    core_relations: list[str] = Field(default_factory=list)
    initial_knowledge: list[str] = Field(default_factory=list)
    opening_scenes: list[str] = Field(default_factory=list)
    plot_hooks: list[str] = Field(default_factory=list)


class WorkspaceDesignRequest(BaseModel):
    prompt: str = Field(min_length=1)
    model: str | None = None


class WorkspaceDesignResult(BaseModel):
    model: str
    blueprint: WorkspaceBlueprint
    sequence: list[str] = Field(default_factory=list)
    raw_text: str


class ConversationTurn(BaseModel):
    role: str
    content: str


class WorkspaceChatRequest(BaseModel):
    workspace_id: str = Field(default="royal-mystery", min_length=1)
    prompt: str = Field(min_length=1)
    model: str | None = None
    artifact_type: str | None = None
    artifact_payload: dict[str, Any] | None = None
    conversation_history: list[ConversationTurn] = Field(default_factory=list)


class WorkspaceChatResult(BaseModel):
    workspace_id: str
    model: str
    answer: str
    follow_up_questions: list[str] = Field(default_factory=list)
    proposed_additions: list[dict[str, str]] = Field(default_factory=list)
    context_summary: str
    raw_text: str

class CodexGenerateRequest(BaseModel):
    workspace_id: str | None = None
    mode: str
    prompt: str = Field(min_length=1)
    model: str | None = None
    chapter: int | None = Field(default=None, ge=0)
    pov_character_id: str | None = None

    @model_validator(mode="after")
    def validate_scene_requirements(self) -> "CodexGenerateRequest":
        if self.mode not in {"setting", "scene"}:
            raise ValueError("mode must be one of: setting, scene")
        if self.mode == "scene":
            if self.chapter is None:
                raise ValueError("chapter is required for scene generation")
            if not self.pov_character_id:
                raise ValueError("pov_character_id is required for scene generation")
        return self


class SceneWorkflowRequest(BaseModel):
    workspace_id: str | None = None
    scene_id: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    model: str | None = None


class CodexGenerationResult(BaseModel):
    mode: str
    model: str
    raw_text: str
    setting: GeneratedSetting | None = None
    scene: GeneratedScene | None = None


class SceneWorkflowResult(BaseModel):
    scene_id: str
    model: str
    plan: ScenePlan
    draft: GeneratedScene
    review: SceneReview
    raw_plan_text: str
    raw_draft_text: str
    raw_review_text: str


class MarketWritingWorkflowResult(BaseModel):
    workspace_id: str
    model: str
    market_research: MarketResearchMetadata
    writing_strategy: WritingStrategy
    draft: GeneratedScene
    editorial_update: EditorialUpdate
    sequence: list[str] = Field(default_factory=list)
    raw_market_text: str
    raw_strategy_text: str
    raw_draft_text: str
    raw_editor_text: str


class CodexService(Protocol):
    def status(self) -> CodexStatus: ...

    def generate(self, request: CodexGenerateRequest, *, workspace: StoryWorkspace) -> CodexGenerationResult: ...

    def generate_workspace_design(self, request: WorkspaceDesignRequest) -> WorkspaceDesignResult: ...

    def chat_about_workspace(self, request: WorkspaceChatRequest, *, workspace: StoryWorkspace) -> WorkspaceChatResult: ...

    def chat_about_ontology(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]: ...

    def generate_current_writing(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]: ...

    def revise_writing(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]: ...

    def extract_ontology_from_writing(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]: ...

    def generate_scene_workflow(
        self, request: SceneWorkflowRequest, *, workspace: StoryWorkspace
    ) -> SceneWorkflowResult: ...

    def generate_market_writing_workflow(
        self, request: MarketWritingWorkflowRequest, *, workspace: StoryWorkspace
    ) -> MarketWritingWorkflowResult: ...


def extract_json_object(raw_text: str) -> dict[str, Any]:
    candidates: list[str] = []
    candidates.extend(re.findall(r"```json\s*(\{.*?\})\s*```", raw_text, flags=re.DOTALL | re.IGNORECASE))
    if "{" in raw_text and "}" in raw_text:
        start = raw_text.find("{")
        end = raw_text.rfind("}")
        if start < end:
            candidates.append(raw_text[start : end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("No JSON object found in model response")


class PlotForgeCodexService:
    def __init__(self, hermes_auth_available: bool | None = None) -> None:
        self._runtime: dict[str, Any] | None = None
        self._models: list[str] | None = None
        self._hermes_auth_available = hermes_auth_available

    def status(self) -> CodexStatus:
        try:
            runtime = self._get_runtime()
            models = self._get_models(str(runtime.get("api_key", "")))
            return CodexStatus(
                connected=True,
                provider=str(runtime.get("provider", "openai-codex")),
                source=str(runtime.get("source", "hermes-auth-store")),
                base_url=runtime.get("base_url"),
                default_model=self._resolve_model(None, models=models),
                available_models=models,
                auth_mode=runtime.get("auth_mode"),
            )
        except Exception as exc:
            return CodexStatus(connected=False, error=str(exc))

    def generate(self, request: CodexGenerateRequest, *, workspace: StoryWorkspace) -> CodexGenerationResult:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        model = self._resolve_model(request.model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions(request.mode),
            user_prompt=self._build_user_prompt(request, workspace),
        )
        payload = extract_json_object(raw_text)
        if request.mode == "setting":
            return CodexGenerationResult(
                mode="setting",
                model=model,
                raw_text=raw_text,
                setting=GeneratedSetting.model_validate(payload),
            )
        return CodexGenerationResult(
            mode="scene",
            model=model,
            raw_text=raw_text,
            scene=GeneratedScene.model_validate(payload),
        )


    def generate_workspace_design(self, request: WorkspaceDesignRequest) -> WorkspaceDesignResult:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        model = self._resolve_model(request.model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("workspace_design"),
            user_prompt=self._build_workspace_design_prompt(request),
        )
        blueprint = WorkspaceBlueprint.model_validate(extract_json_object(raw_text))
        return WorkspaceDesignResult(
            model=model,
            blueprint=blueprint,
            sequence=["장르/독자 약속", "세계 규칙", "인물·세력·장소", "초기 온톨로지", "오프닝 후킹"],
            raw_text=raw_text,
        )

    def chat_about_workspace(self, request: WorkspaceChatRequest, *, workspace: StoryWorkspace) -> WorkspaceChatResult:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        model = self._resolve_workflow_model(request.model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("workspace_chat"),
            user_prompt=self._build_workspace_chat_prompt(request, workspace),
        )
        payload = extract_json_object(raw_text)
        payload.setdefault("workspace_id", request.workspace_id)
        payload.setdefault("model", model)
        return WorkspaceChatResult.model_validate({**payload, "workspace_id": request.workspace_id, "model": model, "raw_text": raw_text})

    def chat_about_ontology(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        requested_model = str(request.get("model") or "") or None
        model = self._resolve_workflow_model(requested_model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("ontology_chat"),
            user_prompt=self._build_ontology_chat_prompt(request, context),
        )
        payload = extract_json_object(raw_text)
        candidates = payload.get("ontology_candidates") or []
        if not isinstance(candidates, list):
            candidates = []
        return {
            "model": model,
            "answer": str(payload.get("answer") or ""),
            "ontology_candidates": candidates,
            "raw_text": raw_text,
        }

    def generate_current_writing(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        requested_model = str(request.get("model") or "") or None
        model = self._resolve_workflow_model(requested_model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("current_writing"),
            user_prompt=self._build_current_writing_prompt(request, context),
        )
        payload = extract_json_object(raw_text)
        changes = payload.get("ontology_changes") or []
        if not isinstance(changes, list):
            changes = []
        return {
            "model": model,
            "title": str(payload.get("title") or ""),
            "body": str(payload.get("body") or payload.get("draft") or ""),
            "ontology_changes": changes,
            "raw_text": raw_text,
        }

    def revise_writing(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        requested_model = str(request.get("model") or "") or None
        model = self._resolve_workflow_model(requested_model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("writing_revision"),
            user_prompt=self._build_writing_revision_prompt(request, context),
        )
        payload = extract_json_object(raw_text)
        changes = payload.get("ontology_changes") or []
        if not isinstance(changes, list):
            changes = []
        return {
            "model": model,
            "body": str(payload.get("body") or ""),
            "ontology_changes": changes,
            "raw_text": raw_text,
        }

    def extract_ontology_from_writing(self, request: dict[str, Any], *, context: dict[str, Any]) -> dict[str, Any]:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        requested_model = str(request.get("model") or "") or None
        model = self._resolve_workflow_model(requested_model, models=models)
        raw_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("writing_ontology_extract"),
            user_prompt=self._build_writing_ontology_extract_prompt(request, context),
        )
        payload = extract_json_object(raw_text)
        candidates = payload.get("ontology_candidates") or []
        conflicts = payload.get("conflicts") or []
        if not isinstance(candidates, list):
            candidates = []
        if not isinstance(conflicts, list):
            conflicts = []
        return {
            "model": model,
            "answer": str(payload.get("answer") or ""),
            "ontology_candidates": candidates,
            "conflicts": conflicts,
            "raw_text": raw_text,
        }

    def generate_scene_workflow(self, request: SceneWorkflowRequest, *, workspace: StoryWorkspace) -> SceneWorkflowResult:
        scene = workspace.scenes[request.scene_id]
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        model = self._resolve_workflow_model(request.model, models=models)

        raw_plan_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("scene_plan"),
            user_prompt=self._build_scene_plan_prompt(request, workspace, scene),
        )
        plan = ScenePlan.model_validate(extract_json_object(raw_plan_text))

        raw_draft_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("scene_draft"),
            user_prompt=self._build_scene_draft_prompt(request, workspace, scene, plan),
        )
        draft = GeneratedScene.model_validate(extract_json_object(raw_draft_text))

        validation_issues = self._review_validation_issues(workspace, scene, draft)
        raw_review_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("scene_review"),
            user_prompt=self._build_scene_review_prompt(request, workspace, scene, plan, draft, validation_issues),
        )
        review_payload = extract_json_object(raw_review_text)
        review_payload = self._normalize_review_payload(review_payload, validation_issues)
        review = SceneReview.model_validate(review_payload)

        return SceneWorkflowResult(
            scene_id=request.scene_id,
            model=model,
            plan=plan,
            draft=draft,
            review=review,
            raw_plan_text=raw_plan_text,
            raw_draft_text=raw_draft_text,
            raw_review_text=raw_review_text,
        )

    def generate_market_writing_workflow(
        self, request: MarketWritingWorkflowRequest, *, workspace: StoryWorkspace
    ) -> MarketWritingWorkflowResult:
        runtime = self._get_runtime()
        models = self._get_models(str(runtime.get("api_key", "")))
        model = self._resolve_workflow_model(request.model, models=models)

        raw_market_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("market_research"),
            user_prompt=self._build_market_research_prompt(request, workspace),
        )
        market_research = MarketResearchMetadata.model_validate(extract_json_object(raw_market_text))

        raw_strategy_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("writing_strategy"),
            user_prompt=self._build_writing_strategy_prompt(request, workspace, market_research),
        )
        writing_strategy = WritingStrategy.model_validate(extract_json_object(raw_strategy_text))

        raw_draft_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("ontology_writer"),
            user_prompt=self._build_market_draft_prompt(request, workspace, market_research, writing_strategy),
        )
        draft = GeneratedScene.model_validate(extract_json_object(raw_draft_text))

        validation_issues = workspace.all_scene_issues()
        raw_editor_text = self._request_text(
            base_url=str(runtime["base_url"]),
            api_key=str(runtime["api_key"]),
            model=model,
            instructions=self._build_instructions("editorial_update"),
            user_prompt=self._build_editorial_update_prompt(
                request, workspace, market_research, writing_strategy, draft, validation_issues
            ),
        )
        editor_payload = extract_json_object(raw_editor_text)
        editor_payload.setdefault("validation_issues", validation_issues)
        editorial_update = EditorialUpdate.model_validate(editor_payload)

        return MarketWritingWorkflowResult(
            workspace_id=request.workspace_id,
            model=model,
            market_research=market_research,
            writing_strategy=writing_strategy,
            draft=draft,
            editorial_update=editorial_update,
            sequence=["시장 조사", "집필 전략", "온톨로지 기반 집필", "편집/온톨로지 업데이트"],
            raw_market_text=raw_market_text,
            raw_strategy_text=raw_strategy_text,
            raw_draft_text=raw_draft_text,
            raw_editor_text=raw_editor_text,
        )

    def _get_runtime(self) -> dict[str, Any]:
        # The Codex CLI login is re-read on every call so a refreshed token is picked up.
        if self._runtime is None or self._runtime.get("source") == "codex-cli":
            previous = self._runtime
            self._runtime = resolve_hermes_codex_runtime_credentials(self._hermes_auth_available)
            if self._runtime.get("source") == "codex-cli":
                # Re-read the CLI's model list each time too; the account or its cache may have changed.
                self._models = None
            elif previous is not None and previous.get("source") != self._runtime.get("source"):
                self._models = None
        return self._runtime

    def _get_models(self, access_token: str) -> list[str]:
        if self._models is not None:
            return self._models
        # The Hermes model list is for the ChatGPT login; with an API key use the configured names.
        if (self._runtime or {}).get("source") == "codex-cli":
            self._models = _codex_cli_models() or _fallback_models()
            return self._models
        if self._hermes_auth_available is False or (self._runtime or {}).get("provider") == "openai":
            self._models = _fallback_models()
            return self._models
        try:
            from hermes_cli.codex_models import get_codex_model_ids
        except Exception:
            hermes_repo = Path(os.environ.get("HERMES_REPO_PATH", "~/.hermes/hermes-agent")).expanduser()
            if str(hermes_repo) not in sys.path:
                sys.path.insert(0, str(hermes_repo))
            try:
                from hermes_cli.codex_models import get_codex_model_ids
            except Exception:
                self._models = _fallback_models()
                return self._models
        self._models = get_codex_model_ids(access_token) or _fallback_models()
        return self._models

    def _resolve_model(self, requested_model: str | None, *, models: list[str]) -> str:
        if requested_model and requested_model in models:
            return requested_model
        env_model = os.environ.get("PLOTFORGE_CODEX_MODEL", "").strip()
        if env_model:
            return env_model
        return models[0]

    def _resolve_workflow_model(self, requested_model: str | None, *, models: list[str]) -> str:
        if requested_model:
            return self._resolve_model(requested_model, models=models)
        preferred = os.environ.get("PLOTFORGE_CODEX_WORKFLOW_MODEL", "").strip()
        if preferred and preferred in models:
            return preferred
        for candidate in ("gpt-5.4-mini", "gpt-5.4", "gpt-5.5"):
            if candidate in models:
                return candidate
        return self._resolve_model(None, models=models)

    def _request_text(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        instructions: str,
        user_prompt: str,
    ) -> str:
        payload = {
            "model": model,
            "instructions": instructions,
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": user_prompt}],
                }
            ],
            "store": False,
            "stream": True,
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        account_id = (self._runtime or {}).get("account_id")
        if account_id:
            headers["chatgpt-account-id"] = str(account_id)
        text_parts: list[str] = []
        with httpx.Client(base_url=base_url, headers=headers, timeout=120) as client:
            with client.stream("POST", "/responses", json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    event_type = event.get("type")
                    if event_type == "response.output_text.delta":
                        delta = event.get("delta")
                        if isinstance(delta, str):
                            text_parts.append(delta)
                    elif event_type == "response.output_text.done" and not text_parts:
                        done_text = event.get("text")
                        if isinstance(done_text, str):
                            text_parts.append(done_text)
        final_text = "".join(text_parts).strip()
        if not final_text:
            raise ValueError("Codex did not return any text output")
        return final_text

    def _build_instructions(self, mode: str) -> str:
        base = (
            "You are PlotForge's Korean fiction-development copilot. "
            "Always answer in Korean. Return exactly one JSON object and nothing else."
        )
        if mode == "workspace_design":
            return (
                f"{base} You are the Workspace Architect agent. Design a new Korean fiction ontology workspace from a short brief. "
                "Separate market/reader promise, world rules, entities, initial relations, knowledge, opening scenes, and hooks. "
                "Keep it compact enough to become a first workspace immediately. "
                '{"title": str, "premise": str, "genre": str, "focus": str, "characters": [str], "factions": [str], "places": [str], "core_relations": [str], "initial_knowledge": [str], "opening_scenes": [str], "plot_hooks": [str]}.'
            )
        if mode == "workspace_chat":
            return (
                f"{base} You are a conversational worldbuilding partner for an existing PlotForge workspace. "
                "Answer questions and improvement requests using the existing workspace plus the provided previous AI artifact/history. "
                "Do not regenerate the whole workspace unless explicitly asked. Keep proposed changes as reviewable additions, not applied mutations. "
                '{"answer": str, "follow_up_questions": [str], "proposed_additions": [{"kind": str, "target": str, "detail": str}], "context_summary": str}.'
            )
        if mode == "ontology_chat":
            return (
                f"{base} You are the Ontology Agent for an existing long-form fiction workspace. "
                "Use the full provided ontology, manuscript summaries, and conversation history. First answer the user's ontology question in Korean. "
                "Then return ONLY concrete ontology update candidates that you infer from your own answer and the current ontology context. "
                "Never turn the user's chat text itself into a candidate. Never create generic memo/chat candidates. "
                "Candidates must be real ontology elements of type Entity, Relation, State, Event, Knowledge, Scene, Constraint, or Time. "
                "If no concrete ontology update is warranted, return an empty ontology_candidates array. "
                "For Relation candidates, target_name should be '주체 → 술어 → 객체'. "
                '{"answer": str, "ontology_candidates": [{"change_type": "추가|수정|삭제", "target_type": "Entity|Relation|State|Event|Knowledge|Scene|Constraint|Time", "target_name": str, "description": str}]}.'
            )
        if mode == "writing_ontology_extract":
            return (
                f"{base} You are the Episode Ontology Extraction Agent for a long-form fiction workspace. "
                "Read the provided episode manuscript together with the accepted ontology and previous episode summaries. "
                "Extract only concrete ontology update candidates that are evidenced by the episode manuscript or necessary to resolve conflicts with existing ontology. "
                "Do not copy the user's instruction or generic summary into candidates. Never create memo/chat candidates. "
                "Separate new elements, changed states/knowledge, timeline validity, and conflicts. Candidates must be Entity, Relation, State, Event, Knowledge, Scene, Constraint, or Time. "
                "For Relation target_name use '주체 → 술어 → 객체'. If no update is warranted, return an empty ontology_candidates array. "
                '{"answer": str, "ontology_candidates": [{"change_type": "추가|수정|삭제", "target_type": "Entity|Relation|State|Event|Knowledge|Scene|Constraint|Time", "target_name": str, "description": str}], "conflicts": [{"level": str, "summary": str, "existing": str, "incoming": str}]}.'
            )
        if mode == "current_writing":
            return (
                f"{base} You are the Current Episode Writer Agent inside PlotForge. "
                "Rewrite or continue ONLY the selected current episode manuscript using the full ontology, current manuscript body, unresolved hooks, and user's episode goal. "
                "Do not create the next episode. Do not repeat a canned template. Preserve continuity, Korean prose style, and known facts. "
                "If you introduce or sharpen a setting fact, relation, state, event, knowledge, scene, constraint, or time rule, list it in ontology_changes for later review. "
                "Return a complete replacement body for the same current episode, not just notes. "
                '{"title": str, "body": str, "ontology_changes": [{"change_type": "추가|수정|삭제", "target_type": "Entity|Relation|State|Event|Knowledge|Scene|Constraint|Time", "target_name": str, "description": str}]}.'
            )
        if mode == "writing_revision":
            return (
                f"{base} You are the Manuscript Editor Agent inside PlotForge. "
                "Revise the given episode manuscript according to the writer's instruction while keeping its events, facts, and voice unless the instruction asks otherwise. "
                "Use the provided ontology to stay consistent. Return the complete revised body, never notes about the revision. "
                "If the revision introduces or sharpens a setting fact, relation, state, event, knowledge, scene, constraint, or time rule, list it in ontology_changes for later review. "
                '{"body": str, "ontology_changes": [{"change_type": "추가|수정|삭제", "target_type": "Entity|Relation|State|Event|Knowledge|Scene|Constraint|Time", "target_name": str, "description": str}]}.'
            )
        if mode == "setting":
            return (
                f"{base} Build rich but concise setting material for a novel ontology workspace. "
                '{"title": str, "premise": str, "world_rules": [str], "factions": [str], "places": [str], "plot_hooks": [str]}.'
            )
        if mode == "scene":
            return (
                f"{base} Build a scene draft that is continuity-aware and ready for manuscript expansion. "
                '{"title": str, "summary": str, "draft": str, "continuity_notes": [str], "suggested_revealed_facts": [str]}.'
            )
        if mode == "scene_plan":
            return (
                f"{base} You are the Planner agent in a multi-agent fiction workflow. "
                "Design a concise but high-leverage scene plan before drafting. "
                '{"objective": str, "beats": [str], "must_include": [str], "continuity_watchouts": [str]}.'
            )
        if mode == "scene_draft":
            return (
                f"{base} You are the Writer agent in a multi-agent fiction workflow. "
                "Write a vivid Korean draft that obeys the planner contract and continuity constraints. "
                '{"title": str, "summary": str, "draft": str, "continuity_notes": [str], "suggested_revealed_facts": [str]}.'
            )
        if mode == "scene_review":
            return (
                f"{base} You are the Critic agent in a multi-agent fiction workflow. "
                "Review the scene draft, highlight strengths, and propose revisions. "
                'Do not repeat raw validation payloads outside JSON. Use schema: {"verdict": str, "strengths": [str], "revision_notes": [str], "validation_issues": [object]}.'
            )
        if mode == "market_research":
            return (
                f"{base} You are the Market Research agent. Capture metadata for a fiction project before drafting: "
                "target readers, comparable genre patterns, reader promises, cliches to avoid, and positioning. "
                '{"target_readers": [str], "comparable_patterns": [str], "reader_promises": [str], "avoid_cliches": [str], "positioning": str}.'
            )
        if mode == "writing_strategy":
            return (
                f"{base} You are the Writing Strategy agent. Convert market metadata into an episode writing plan that can be checked against ontology. "
                '{"episode_goal": str, "hook": str, "ontology_focus": [str], "beats": [str]}.'
            )
        if mode == "ontology_writer":
            return (
                f"{base} You are the Ontology-based Writer agent. Draft Korean manuscript using market metadata, strategy, and PlotForge ontology constraints. "
                '{"title": str, "summary": str, "draft": str, "continuity_notes": [str], "suggested_revealed_facts": [str]}.'
            )
        if mode == "editorial_update":
            return (
                f"{base} You are the Editor agent. Revise intent, propose ontology updates, line edits, and include validation issues. "
                '{"revision_direction": str, "ontology_changes": [{"kind": str, "target": str, "detail": str}], "line_edits": [str], "validation_issues": [object]}.'
            )
        raise ValueError(f"Unsupported mode: {mode}")


    def _build_workspace_design_prompt(self, request: WorkspaceDesignRequest) -> str:
        return "\n".join(
            [
                f"사용자 세계관/작품 브리프: {request.prompt}",
                "목표: 새 PlotForge 워크스페이스를 바로 만들 수 있는 설계안을 작성한다.",
                "반드시 한국어로, 인물/세력/장소/핵심 관계/초기 지식/오프닝 장면/후킹을 분리한다.",
                "작품 내부 사실과 독자/시장 약속을 혼동하지 말고, focus에는 검증할 온톨로지 축을 적는다.",
            ]
        )

    def _build_workspace_chat_prompt(self, request: WorkspaceChatRequest, workspace: StoryWorkspace) -> str:
        history = [turn.model_dump() for turn in request.conversation_history[-8:]]
        artifact_payload = request.artifact_payload or {}
        return "\n".join(
            [
                self._workspace_overview(workspace),
                f"워크스페이스 ID: {request.workspace_id}",
                f"이전 AI 생성 결과 유형: {request.artifact_type or 'current_workspace'}",
                f"이전 AI 생성 결과/참조 아티팩트: {json.dumps(artifact_payload, ensure_ascii=False)}",
                f"최근 대화: {json.dumps(history, ensure_ascii=False)}",
                f"사용자 질문/피드백: {request.prompt}",
                "목표: 새로 처음부터 생성하지 말고, 위 컨텐츠를 기준으로 질문에 답하거나 추가/수정 후보만 제안한다.",
            ]
        )

    def _build_ontology_chat_prompt(self, request: dict[str, Any], context: dict[str, Any]) -> str:
        history = request.get("conversation_history") or []
        return "\n".join(
            [
                "전체 온톨로지 컨텍스트:",
                json.dumps(context.get("ontology") or {}, ensure_ascii=False),
                "작가가 승인한 설정 업데이트(확정 사실로 취급):",
                json.dumps(context.get("approved_updates") or [], ensure_ascii=False),
                "작품/원고 요약 컨텍스트:",
                json.dumps(context.get("writings") or [], ensure_ascii=False),
                "최근 대화:",
                json.dumps(history[-8:] if isinstance(history, list) else [], ensure_ascii=False),
                f"사용자 요청: {request.get('prompt') or ''}",
                "작업 지침:",
                "1. 먼저 사용자의 요청에 대해 현재 온톨로지 기준으로 한국어 답변을 작성한다.",
                "2. 답변에서 실제로 확정/검토해야 할 온톨로지 요소만 ontology_candidates에 넣는다.",
                "3. 사용자 요청 문장 자체, 대화 요약, 메모, 일반 의견은 후보가 아니다.",
                "4. 후보는 승인 전까지 DB에 적용되지 않는 검토 후보임을 전제로 작성한다.",
            ]
        )

    def _build_writing_ontology_extract_prompt(self, request: dict[str, Any], context: dict[str, Any]) -> str:
        manuscript = context.get("manuscript") or {}
        return "\n".join(
            [
                "전체 온톨로지 컨텍스트:",
                json.dumps(context.get("ontology") or {}, ensure_ascii=False),
                "작가가 승인한 설정 업데이트(확정 사실로 취급):",
                json.dumps(context.get("approved_updates") or [], ensure_ascii=False),
                "이전/전체 화 요약 컨텍스트:",
                json.dumps(context.get("writings") or [], ensure_ascii=False),
                "분석 대상 회차:",
                json.dumps(
                    {
                        "workspace_id": request.get("workspace_id"),
                        "writing_id": request.get("writing_id"),
                        "title": request.get("title") or manuscript.get("title"),
                        "episode": request.get("episode") or manuscript.get("episode"),
                        "chapter": request.get("chapter") or manuscript.get("chapter"),
                        "body": request.get("body") or manuscript.get("body"),
                    },
                    ensure_ascii=False,
                ),
                f"사용자 추출 지시: {request.get('instruction') or ''}",
                "작업 지침:",
                "1. 회차 원고 본문에서 등장한 인물/세력/장소/관계/사건/지식/상태/시간 정보를 추출한다.",
                "2. 기존 온톨로지와 이미 동일한 항목은 다시 후보로 만들지 말고, 변경·충돌·시점 보정이 필요한 항목만 후보화한다.",
                "3. 사용자 추출 지시 문장 자체, 일반 요약, 메모는 후보가 아니다.",
                "4. conflicts에는 기존 온톨로지와 원고 사이의 모순/애매함만 기록한다.",
                "5. Return only the JSON object required by the system prompt.",
            ]
        )

    def _build_writing_revision_prompt(self, request: dict[str, Any], context: dict[str, Any]) -> str:
        manuscript = context.get("manuscript") or {}
        return "\n".join(
            [
                "전체 온톨로지 컨텍스트:",
                json.dumps(context.get("ontology") or {}, ensure_ascii=False),
                "작가가 승인한 설정 업데이트(확정 사실로 취급):",
                json.dumps(context.get("approved_updates") or [], ensure_ascii=False),
                "전체/이전 화 요약 컨텍스트:",
                json.dumps(context.get("writings") or [], ensure_ascii=False),
                "수정할 화 원고:",
                json.dumps(
                    {
                        "title": manuscript.get("title"),
                        "episode": manuscript.get("episode"),
                        "body": manuscript.get("body"),
                    },
                    ensure_ascii=False,
                ),
                f"작가의 수정 지시: {request.get('instruction') or ''}",
                "작업 지침:",
                "1. 수정 지시에 맞게 원고 전체를 고쳐 쓴 완성본을 body에 넣는다.",
                "2. 지시가 없는 부분의 사건과 사실은 바꾸지 않는다.",
                "3. 수정 내용에 대한 설명이나 메모를 본문에 넣지 않는다.",
                "4. Return only the JSON object required by the system prompt.",
            ]
        )

    def _build_current_writing_prompt(self, request: dict[str, Any], context: dict[str, Any]) -> str:
        manuscript = context.get("manuscript") or {}
        return "\n".join(
            [
                "전체 온톨로지 컨텍스트:",
                json.dumps(context.get("ontology") or {}, ensure_ascii=False),
                "작가가 승인한 설정 업데이트(확정 사실로 취급):",
                json.dumps(context.get("approved_updates") or [], ensure_ascii=False),
                "전체/이전 화 요약 컨텍스트:",
                json.dumps(context.get("writings") or [], ensure_ascii=False),
                "현재 선택된 화 원고:",
                json.dumps(
                    {
                        "workspace_id": request.get("workspace_id"),
                        "writing_id": request.get("writing_id") or manuscript.get("id"),
                        "title": manuscript.get("title"),
                        "episode": manuscript.get("episode"),
                        "chapter": manuscript.get("chapter"),
                        "body": manuscript.get("body") or context.get("current_body"),
                    },
                    ensure_ascii=False,
                ),
                "현재 화에 반영할 집필 목표:",
                str(request.get("episode_goal") or context.get("episode_goal") or ""),
                "문체/톤:",
                str(request.get("tone") or context.get("tone") or "장편 연재 톤"),
                "미해결 설정 단서:",
                json.dumps(context.get("unresolved_hooks") or [], ensure_ascii=False),
                "작업 지침:",
                "1. 새 화를 만들지 말고 현재 선택된 화의 본문을 완성본 형태로 다시 작성한다.",
                "2. 전체 온톨로지의 인물·세력·장소·관계·지식·사건·시간 정보를 반드시 근거로 삼는다.",
                "3. 사용자 목표가 현재 화에 어떤 내용으로 들어갈지 장면 행동/대사/단서로 구현한다.",
                "4. 기존 원고의 좋은 문장은 살리되, 같은 문장만 반복하지 말고 목표에 맞게 실제 서사를 진행시킨다.",
                "5. 새 설정은 원고에 암시할 수 있지만 확정 DB 반영은 ontology_changes 후보로만 남긴다.",
                "6. Return only the JSON object required by the system prompt.",
            ]
        )

    def _build_user_prompt(self, request: CodexGenerateRequest, workspace: StoryWorkspace) -> str:
        entity_lines = [f"- {e.id}: {e.name} ({e.entity_type}) / {e.summary}" for e in workspace.entities.values()]
        scene_lines = [
            f"- {s.id}: chapter {s.chapter}, POV={s.pov_character_id}, goal={s.goal}, conflict={s.conflict}"
            for s in workspace.scenes.values()
        ]
        project = workspace.project
        context = [
            f"프로젝트명: {project.name}",
            f"전제: {project.premise}",
            f"장르: {project.genre}",
            f"포커스: {project.focus}",
            "엔티티:",
            *entity_lines,
            "기존 장면:",
            *scene_lines,
            *self._approved_notes_block(workspace),
            f"사용자 요청: {request.prompt}",
        ]
        if request.mode == "scene":
            facts = [fact.fact for fact in workspace.knowledge_for(request.pov_character_id or "", chapter=request.chapter or 0)]
            issues = workspace.all_scene_issues()
            context.extend(
                [
                    f"생성 대상 chapter: {request.chapter}",
                    f"시점 인물 ID: {request.pov_character_id}",
                    f"해당 인물 지식: {json.dumps(facts, ensure_ascii=False)}",
                    f"검증 이슈 참고: {json.dumps(issues, ensure_ascii=False)}",
                ]
            )
        return "\n".join(context)

    def _build_scene_plan_prompt(self, request: SceneWorkflowRequest, workspace: StoryWorkspace, scene: Scene) -> str:
        facts = [fact.fact for fact in workspace.knowledge_for(scene.pov_character_id, chapter=scene.chapter)]
        participants = [workspace.entities[entity_id].name for entity_id in scene.participant_ids if entity_id in workspace.entities]
        return "\n".join(
            [
                self._workspace_overview(workspace),
                f"선택 장면 ID: {scene.id}",
                f"chapter: {scene.chapter}",
                f"POV: {scene.pov_character_id}",
                f"장면 목표: {scene.goal}",
                f"장면 갈등: {scene.conflict}",
                f"참여자: {json.dumps(participants, ensure_ascii=False)}",
                f"POV가 현재 아는 사실: {json.dumps(facts, ensure_ascii=False)}",
                f"사용자 추가 지시: {request.prompt}",
                "이 장면을 쓰기 전에 비트 시트와 주의사항을 먼저 설계해줘.",
            ]
        )

    def _build_scene_draft_prompt(
        self,
        request: SceneWorkflowRequest,
        workspace: StoryWorkspace,
        scene: Scene,
        plan: ScenePlan,
    ) -> str:
        return "\n".join(
            [
                self._workspace_overview(workspace),
                self._scene_context_block(workspace, scene),
                f"planner objective: {plan.objective}",
                f"planner beats: {json.dumps(plan.beats, ensure_ascii=False)}",
                f"must include: {json.dumps(plan.must_include, ensure_ascii=False)}",
                f"continuity watchouts: {json.dumps(plan.continuity_watchouts, ensure_ascii=False)}",
                f"사용자 추가 지시: {request.prompt}",
                "이 계획을 바탕으로 바로 사용할 수 있는 한국어 장면 초안을 작성해줘.",
            ]
        )

    def _build_scene_review_prompt(
        self,
        request: SceneWorkflowRequest,
        workspace: StoryWorkspace,
        scene: Scene,
        plan: ScenePlan,
        draft: GeneratedScene,
        validation_issues: list[dict[str, str | int]],
    ) -> str:
        return "\n".join(
            [
                self._workspace_overview(workspace),
                self._scene_context_block(workspace, scene),
                f"planner objective: {plan.objective}",
                f"planner beats: {json.dumps(plan.beats, ensure_ascii=False)}",
                f"writer summary: {draft.summary}",
                f"writer draft: {draft.draft}",
                f"writer continuity notes: {json.dumps(draft.continuity_notes, ensure_ascii=False)}",
                f"writer suggested revealed facts: {json.dumps(draft.suggested_revealed_facts, ensure_ascii=False)}",
                f"local validator issues: {json.dumps(validation_issues, ensure_ascii=False)}",
                f"사용자 추가 지시: {request.prompt}",
                "비평가로서 강점과 수정 포인트를 짧고 날카롭게 정리해줘.",
            ]
        )

    def _build_market_research_prompt(self, request: MarketWritingWorkflowRequest, workspace: StoryWorkspace) -> str:
        return "\n".join(
            [
                self._workspace_overview(workspace),
                f"워크스페이스 ID: {request.workspace_id}",
                f"대상 회차/원고 ID: {request.episode_id}",
                f"사용자 목표: {request.prompt}",
                "실제 웹 검색이 아니라 현재 작품 정보와 장르 관습을 바탕으로 집필용 시장 메타데이터를 추론해줘.",
            ]
        )

    def _build_writing_strategy_prompt(
        self, request: MarketWritingWorkflowRequest, workspace: StoryWorkspace, market_research: MarketResearchMetadata
    ) -> str:
        return "\n".join(
            [
                self._workspace_overview(workspace),
                f"대상 회차/원고 ID: {request.episode_id}",
                f"시장 조사 메타데이터: {market_research.model_dump_json()}",
                f"사용자 목표: {request.prompt}",
                "시장 메타데이터를 온톨로지 기반 집필 전략으로 변환해줘.",
            ]
        )

    def _build_market_draft_prompt(
        self,
        request: MarketWritingWorkflowRequest,
        workspace: StoryWorkspace,
        market_research: MarketResearchMetadata,
        writing_strategy: WritingStrategy,
    ) -> str:
        return "\n".join(
            [
                self._workspace_overview(workspace),
                f"대상 회차/원고 ID: {request.episode_id}",
                f"시장 조사 메타데이터: {market_research.model_dump_json()}",
                f"집필 전략: {writing_strategy.model_dump_json()}",
                f"사용자 목표: {request.prompt}",
                "장르/독자 약속과 온톨로지 제약을 함께 만족하는 한국어 원고 초안을 작성해줘.",
            ]
        )

    def _build_editorial_update_prompt(
        self,
        request: MarketWritingWorkflowRequest,
        workspace: StoryWorkspace,
        market_research: MarketResearchMetadata,
        writing_strategy: WritingStrategy,
        draft: GeneratedScene,
        validation_issues: list[dict[str, str | int]],
    ) -> str:
        return "\n".join(
            [
                self._workspace_overview(workspace),
                f"대상 회차/원고 ID: {request.episode_id}",
                f"시장 조사 메타데이터: {market_research.model_dump_json()}",
                f"집필 전략: {writing_strategy.model_dump_json()}",
                f"초안: {draft.model_dump_json()}",
                f"현재 온톨로지 검증 이슈: {json.dumps(validation_issues, ensure_ascii=False)}",
                "편집자로서 퇴고 방향, 라인 수정, 온톨로지 업데이트 후보를 제안해줘. 실제 DB 변경이 아니라 제안 목록으로만 반환해줘.",
            ]
        )

    def _workspace_overview(self, workspace: StoryWorkspace) -> str:
        entity_lines = [f"- {e.id}: {e.name} / {e.summary}" for e in workspace.entities.values()]
        scene_lines = [
            f"- {s.id}: chapter {s.chapter}, POV={s.pov_character_id}, goal={s.goal}, conflict={s.conflict}"
            for s in workspace.scenes.values()
        ]
        return "\n".join(
            [
                f"프로젝트명: {workspace.project.name}",
                f"전제: {workspace.project.premise}",
                f"장르: {workspace.project.genre}",
                f"포커스: {workspace.project.focus}",
                "엔티티:",
                *entity_lines,
                "장면 목록:",
                *scene_lines,
                *self._approved_notes_block(workspace),
            ]
        )

    def _approved_notes_block(self, workspace: StoryWorkspace) -> list[str]:
        if not workspace.approved_notes:
            return []
        return ["작가가 승인한 설정 업데이트(확정 사실로 취급):", *[f"- {note}" for note in workspace.approved_notes]]

    def _scene_context_block(self, workspace: StoryWorkspace, scene: Scene) -> str:
        pov_facts = [fact.fact for fact in workspace.knowledge_for(scene.pov_character_id, chapter=scene.chapter)]
        relations = [
            f"{rel.subject_id}:{rel.predicate}:{rel.object_id}"
            for rel in workspace.active_relations_for(scene.pov_character_id, chapter=scene.chapter)
        ]
        return "\n".join(
            [
                f"scene id: {scene.id}",
                f"scene chapter: {scene.chapter}",
                f"scene pov: {scene.pov_character_id}",
                f"scene goal: {scene.goal}",
                f"scene conflict: {scene.conflict}",
                f"scene participants: {json.dumps(scene.participant_ids, ensure_ascii=False)}",
                f"scene location: {scene.location_id}",
                f"scene revealed facts in ontology: {json.dumps(scene.revealed_facts, ensure_ascii=False)}",
                f"POV known facts: {json.dumps(pov_facts, ensure_ascii=False)}",
                f"active POV relations: {json.dumps(relations, ensure_ascii=False)}",
            ]
        )

    def _review_validation_issues(
        self, workspace: StoryWorkspace, scene: Scene, draft: GeneratedScene
    ) -> list[dict[str, str | int]]:
        issues = list(workspace.validate_scene(scene.id))
        known_facts = {fact.fact for fact in workspace.knowledge_for(scene.pov_character_id, chapter=scene.chapter)}
        for fact in draft.suggested_revealed_facts:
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
        deduped: list[dict[str, str | int]] = []
        seen: set[tuple[str, str, str, int]] = set()
        for issue in issues:
            signature = (
                str(issue.get("code", "")),
                str(issue.get("scene_id", "")),
                str(issue.get("fact", "")),
                int(issue.get("chapter", 0)),
            )
            if signature in seen:
                continue
            seen.add(signature)
            deduped.append(issue)
        return deduped

    def _normalize_review_payload(
        self,
        payload: dict[str, Any],
        validation_issues: list[dict[str, str | int]],
    ) -> dict[str, Any]:
        normalized = dict(payload)
        verdict_text = str(normalized.get("verdict", "")).strip()
        lowered = verdict_text.lower()
        revision_notes = normalized.get("revision_notes") or []
        if verdict_text not in {"approved", "revise", "blocked"}:
            if any(token in lowered for token in ["approved", "approve", "통과", "승인"]) and not revision_notes:
                normalized["verdict"] = "approved"
            elif any(token in lowered for token in ["blocked", "실패", "불가"]):
                normalized["verdict"] = "blocked"
            else:
                normalized["verdict"] = "revise"
        normalized["validation_issues"] = validation_issues
        return normalized


def _fallback_models() -> list[str]:
    env_model = os.environ.get("PLOTFORGE_CODEX_MODEL", "").strip()
    if env_model:
        return [env_model, *[m for m in FALLBACK_MODELS if m != env_model]]
    return FALLBACK_MODELS.copy()


def _load_runtime_from_auth_json() -> dict[str, Any]:
    auth_path = Path(os.environ.get("PLOTFORGE_HERMES_AUTH_PATH", "~/.hermes/auth.json")).expanduser()
    if not auth_path.exists():
        raise RuntimeError(f"Hermes auth.json을 찾지 못했습니다: {auth_path}")
    data = json.loads(auth_path.read_text(encoding="utf-8"))
    providers = data.get("providers", {}) if isinstance(data, dict) else {}
    provider_meta = providers.get("openai-codex", {}) if isinstance(providers, dict) else {}
    credential_pool = data.get("credential_pool", {}) if isinstance(data, dict) else {}
    pool = credential_pool.get("openai-codex", []) if isinstance(credential_pool, dict) else []
    record = pool[0] if pool else {}
    api_key = str(record.get("access_token", "") or "").strip()
    base_url = str(record.get("base_url", "https://chatgpt.com/backend-api/codex") or "").strip()
    if not api_key:
        raise RuntimeError("Hermes auth.json에 openai-codex access_token이 없습니다.")
    return {
        "provider": "openai-codex",
        "source": str(record.get("source", "auth-json-fallback")),
        "api_key": api_key,
        "base_url": base_url,
        "auth_mode": provider_meta.get("auth_mode") or record.get("auth_type") or "chatgpt",
    }


CODEX_OAUTH_TOKEN_URL = "https://auth.openai.com/oauth/token"
CODEX_OAUTH_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"


def _codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()


def _codex_auth_path() -> Path:
    configured = os.environ.get("PLOTFORGE_CODEX_AUTH_PATH", "").strip()
    return Path(configured).expanduser() if configured else _codex_home() / "auth.json"


def _jwt_expiry(token: str) -> float | None:
    import base64

    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return float(json.loads(base64.urlsafe_b64decode(part))["exp"])
    except Exception:
        return None


def _refresh_codex_tokens(auth_path: Path, data: dict[str, Any]) -> dict[str, Any]:
    tokens = dict(data["tokens"])
    used_refresh_token = tokens["refresh_token"]
    response = httpx.post(
        CODEX_OAUTH_TOKEN_URL,
        json={
            "client_id": CODEX_OAUTH_CLIENT_ID,
            "grant_type": "refresh_token",
            "refresh_token": used_refresh_token,
            "scope": "openid profile email",
        },
        timeout=30,
    )
    response.raise_for_status()
    fresh = response.json()
    for key in ("id_token", "access_token", "refresh_token"):
        if fresh.get(key):
            tokens[key] = fresh[key]
    refreshed = {**data, "tokens": tokens, "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    latest = _read_codex_auth(auth_path)
    if (latest.get("tokens") or {}).get("refresh_token") != used_refresh_token:
        # The Codex CLI refreshed or a different login was saved meanwhile; leave its file alone.
        return refreshed
    # Only the tokens are ours to replace; keep anything else the Codex CLI wrote.
    data = {**latest, "tokens": {**(latest.get("tokens") or {}), **tokens}, "last_refresh": refreshed["last_refresh"]}
    # Write back the same way the Codex CLI does, so the CLI and PlotForge keep sharing one login.
    fd, tmp = tempfile.mkstemp(dir=str(auth_path.parent), prefix=".auth.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, auth_path)
    return data


def _read_codex_auth(auth_path: Path) -> dict[str, Any]:
    try:
        data = json.loads(auth_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


_codex_refresh_lock = threading.Lock()
CODEX_REFRESH_RACE_WAIT_SECONDS = 5.0


def _codex_token_expiring(token: str) -> bool:
    expires_at = _jwt_expiry(token)
    return expires_at is not None and expires_at - time.time() < 300


def _refresh_codex_tokens_locked(auth_path: Path) -> dict[str, Any]:
    """Refresh tokens once at a time; refresh tokens rotate, so a second refresh with the old one fails."""
    import fcntl

    with _codex_refresh_lock, open(auth_path.with_name(auth_path.name + ".plotforge.lock"), "w") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        # Another request (or the Codex CLI) may have refreshed while we waited.
        data = json.loads(auth_path.read_text(encoding="utf-8"))
        tokens = data.get("tokens") or {}
        if not _codex_token_expiring(str(tokens.get("access_token", ""))):
            return data
        try:
            return _refresh_codex_tokens(auth_path, data)
        except httpx.HTTPError:
            # The Codex CLI may have used the same rotating refresh token first; wait briefly for it to save.
            deadline = time.time() + CODEX_REFRESH_RACE_WAIT_SECONDS
            while True:
                latest = _read_codex_auth(auth_path)
                latest_tokens = latest.get("tokens") or {}
                if latest_tokens.get("refresh_token") != tokens.get("refresh_token") and not _codex_token_expiring(
                    str(latest_tokens.get("access_token", ""))
                ):
                    return latest
                if time.time() >= deadline:
                    raise
                time.sleep(0.5)


def _load_runtime_from_codex_auth() -> dict[str, Any]:
    """The ChatGPT login saved by `codex login` (~/.codex/auth.json)."""
    auth_path = _codex_auth_path()
    if not auth_path.exists():
        raise RuntimeError(f"Codex auth.json을 찾지 못했습니다: {auth_path} (`codex login`으로 로그인하세요)")
    data = json.loads(auth_path.read_text(encoding="utf-8"))
    tokens = data.get("tokens") or {}
    access_token = str(tokens.get("access_token", "") or "").strip()
    if not access_token:
        raise RuntimeError("Codex auth.json에 ChatGPT 로그인 토큰이 없습니다. `codex login`으로 로그인하세요.")
    if _codex_token_expiring(access_token) and tokens.get("refresh_token"):
        data = _refresh_codex_tokens_locked(auth_path)
        tokens = data["tokens"]
        access_token = tokens["access_token"]
    return {
        "provider": "openai-codex",
        "source": "codex-cli",
        "api_key": access_token,
        "account_id": tokens.get("account_id"),
        "base_url": os.environ.get("PLOTFORGE_CODEX_BASE_URL", "").strip() or "https://chatgpt.com/backend-api/codex",
        "auth_mode": data.get("auth_mode") or "chatgpt",
    }


def _codex_cli_models() -> list[str]:
    """Models the Codex CLI lists for this ChatGPT account, from its own cache."""
    try:
        cache = json.loads((_codex_home() / "models_cache.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    models = cache.get("models", []) if isinstance(cache, dict) else []
    return [str(m["slug"]) for m in models if isinstance(m, dict) and m.get("slug") and m.get("visibility") == "list"]


def _api_key_runtime() -> dict[str, Any] | None:
    """An OpenAI API key set on the server wins over the Hermes ChatGPT login."""
    api_key = (os.environ.get("PLOTFORGE_OPENAI_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")).strip()
    if not api_key:
        return None
    base_url = os.environ.get("PLOTFORGE_OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"
    return {"provider": "openai", "source": "api-key", "api_key": api_key, "base_url": base_url, "auth_mode": "api_key"}


def resolve_hermes_codex_runtime_credentials(hermes_auth_available: bool | None = None) -> dict[str, Any]:
    api_key_runtime = _api_key_runtime()
    if api_key_runtime:
        return api_key_runtime
    should_try_hermes = hermes_auth_available is not False
    if should_try_hermes:
        try:
            from hermes_cli.auth import resolve_codex_runtime_credentials
        except Exception:
            hermes_repo = Path(os.environ.get("HERMES_REPO_PATH", "~/.hermes/hermes-agent")).expanduser()
            if str(hermes_repo) not in sys.path:
                sys.path.insert(0, str(hermes_repo))
            try:
                from hermes_cli.auth import resolve_codex_runtime_credentials
            except Exception:
                resolve_codex_runtime_credentials = None
        if resolve_codex_runtime_credentials is not None:
            creds = resolve_codex_runtime_credentials(refresh_if_expiring=True)
            api_key = str(creds.get("api_key", "") or "").strip()
            if api_key:
                return creds
    try:
        return _load_runtime_from_auth_json()
    except Exception:
        pass
    try:
        return _load_runtime_from_codex_auth()
    except Exception as exc:
        raise RuntimeError(
            "ChatGPT 로그인을 찾지 못했습니다. 이 컴퓨터에서 `codex login`을 실행하거나 Hermes 로그인 상태를 확인하세요."
        ) from exc
