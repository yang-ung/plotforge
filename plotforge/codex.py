from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field, model_validator

from plotforge.ontology import StoryWorkspace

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


class CodexGenerationResult(BaseModel):
    mode: str
    model: str
    raw_text: str
    setting: GeneratedSetting | None = None
    scene: GeneratedScene | None = None


class CodexService(Protocol):
    def status(self) -> CodexStatus: ...

    def generate(self, request: CodexGenerateRequest, *, workspace: StoryWorkspace) -> CodexGenerationResult: ...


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
                'JSON schema: {"title": str, "premise": str, "world_rules": [str], "factions": [str], "places": [str], "plot_hooks": [str]}.'
            )
        return (
            f"{base} Build a scene draft that is continuity-aware and ready for manuscript expansion. "
            'JSON schema: {"title": str, "summary": str, "draft": str, "continuity_notes": [str], "suggested_revealed_facts": [str]}.'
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
