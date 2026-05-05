from __future__ import annotations

import json
import os
import re
import sys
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


CodexSettingDraft = GeneratedSetting
CodexSceneDraft = GeneratedScene


class CodexGenerateRequest(BaseModel):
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


class CodexService(Protocol):
    def status(self) -> CodexStatus: ...

    def generate(self, request: CodexGenerateRequest, *, workspace: StoryWorkspace) -> CodexGenerationResult: ...

    def generate_scene_workflow(
        self, request: SceneWorkflowRequest, *, workspace: StoryWorkspace
    ) -> SceneWorkflowResult: ...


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

    def _get_runtime(self) -> dict[str, Any]:
        if self._runtime is None:
            self._runtime = resolve_hermes_codex_runtime_credentials(self._hermes_auth_available)
        return self._runtime

    def _get_models(self, access_token: str) -> list[str]:
        if self._models is not None:
            return self._models
        if self._hermes_auth_available is False:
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
        raise ValueError(f"Unsupported mode: {mode}")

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
            ]
        )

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


def resolve_hermes_codex_runtime_credentials(hermes_auth_available: bool | None = None) -> dict[str, Any]:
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
    except Exception as exc:
        raise RuntimeError("Hermes Codex OAuth helper를 찾지 못했습니다. Hermes 로그인 상태를 확인하세요.") from exc
