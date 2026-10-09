from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from plotforge.auth import (
    SESSION_COOKIE,
    SESSION_DAYS,
    AttemptLimiter,
    AuthError,
    LoginRequest,
    SignupRequest,
    TooManyAttempts,
    authenticate,
    create_session,
    end_session,
    login_required,
    signup,
    user_for_session,
)
from plotforge.codex import (
    CodexGenerateRequest,
    CodexService,
    MarketWritingWorkflowRequest,
    PlotForgeCodexService,
    SceneWorkflowRequest,
    WorkspaceChatRequest,
    WorkspaceDesignRequest,
)
from plotforge.ontology import StoryWorkspace, build_demo_workspace
from plotforge.workspaces import (
    CreateWorkspaceRequest,
    CreateWritingRequest,
    DeleteRefusedError,
    NextEpisodeRequest,
    OntologyAgentChatRequest,
    ParagraphEditRequest,
    StoryHookUpdateRequest,
    UpdateWritingRequest,
    WritingAiEditRequest,
    WritingOntologyExtractRequest,
    WritingTextRequest,
    analyze_text,
    build_workspace_registry,
    chat_about_ontology,
    check_writing_consistency,
    create_workspace,
    StaleRevisionError,
    create_writing,
    decide_ontology_candidate,
    delete_workspace,
    delete_writing,
    edit_writing_with_ai,
    edit_writing_paragraph,
    extract_ontology_from_writing,
    generate_next_episode,
    list_workspaces,
    update_story_hook,
    update_writing,
    reset_current_user,
    set_current_user,
    workspace_for_ai,
    workspace_payload as registry_workspace_payload,
)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_WORKSPACE_PATH = BASE_DIR / "data" / "demo_workspace.json"


def create_app(
    *,
    workspace_json_path: str | Path | None = None,
    codex_service: CodexService | None = None,
    require_login: bool | None = None,
) -> FastAPI:
    app = FastAPI(title="PlotForge", version="0.1.0")
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
    login_on = login_required() if require_login is None else require_login
    app.add_middleware(SessionMiddleware, require_login=login_on)

    configured_path = Path(workspace_json_path) if workspace_json_path else _configured_workspace_path()
    service = codex_service or PlotForgeCodexService()
    use_registry = workspace_json_path is None and os.environ.get("PLOTFORGE_WORKSPACE_JSON") is None

    @lru_cache(maxsize=1)
    def load_workspace() -> StoryWorkspace:
        return _load_workspace(configured_path)

    def build_workspace_payload(workspace: StoryWorkspace) -> dict:
        return {
            "project": workspace.project.model_dump(),
            "summary": workspace.summary(),
            "entities": [entity.model_dump() for entity in workspace.entities.values()],
            "relations": [relation.model_dump() for relation in workspace.relations.values()],
            "knowledge_facts": [fact.model_dump() for fact in workspace.knowledge_facts.values()],
            "events": [event.model_dump() for event in workspace.events.values()],
            "scenes": [scene.model_dump() for scene in workspace.scenes.values()],
            "scene_validation_issues": workspace.all_scene_issues(),
        }

    def current_workspace(workspace_id: str | None = None) -> StoryWorkspace:
        if use_registry:
            try:
                return workspace_for_ai(workspace_id or "royal-mystery")
            except KeyError:
                raise HTTPException(status_code=404, detail="workspace not found") from None
        return load_workspace()

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": "서버에서 예상하지 못한 오류가 났어요. 잠시 후 다시 시도해 주세요."})

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        workspace = current_workspace()
        user = request.scope.get("plotforge_user")
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "project_name": "PlotForge",
                "page_title": "장편 집필·설정 관리 작업실",
                "workspace_name": workspace.project.name,
                "current_user": user.public() if user else None,
            },
        )

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        if not login_on or request.scope.get("plotforge_user"):
            return RedirectResponse("/", status_code=303)
        return templates.TemplateResponse(
            request,
            "login.html",
            {"invite_code_required": bool(os.environ.get("PLOTFORGE_SIGNUP_CODE", "").strip())},
        )

    def _session_response(request: Request, user) -> JSONResponse:
        response = JSONResponse({"user": user.public()})
        response.set_cookie(
            SESSION_COOKIE,
            create_session(user),
            max_age=SESSION_DAYS * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=_is_https(request),
        )
        return response

    # Per address+email for password guessing, per address for spraying many emails or invite codes.
    account_attempts = AttemptLimiter(max_failures=5, window_seconds=15 * 60)
    address_attempts = AttemptLimiter(max_failures=20, window_seconds=15 * 60)

    def _guarded(request: Request, email: str, kind: str, action, failure_status: int):
        address = _client_address(request)
        keys = [(account_attempts, f"{kind}:{address}:{email.strip().lower()}"), (address_attempts, f"{kind}:{address}")]
        try:
            for limiter, key in keys:
                limiter.check(key)
            result = action()
        except TooManyAttempts as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from None
        except AuthError as exc:
            for limiter, key in keys:
                limiter.fail(key)
            raise HTTPException(status_code=failure_status, detail=str(exc)) from None
        account_attempts.clear(keys[0][1])
        return result

    @app.post("/api/auth/signup")
    def signup_route(request: Request, payload: SignupRequest) -> JSONResponse:
        user = _guarded(request, payload.email, "signup", lambda: signup(payload), 400)
        return _session_response(request, user)

    @app.post("/api/auth/login")
    def login_route(request: Request, payload: LoginRequest) -> JSONResponse:
        user = _guarded(request, payload.email, "login", lambda: authenticate(payload), 401)
        return _session_response(request, user)

    @app.post("/api/auth/logout")
    def logout_route(request: Request) -> JSONResponse:
        end_session(request.cookies.get(SESSION_COOKIE))
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE)
        return response

    @app.get("/api/auth/me")
    def me_route(request: Request) -> dict:
        user = request.scope.get("plotforge_user")
        return {"login_required": login_on, "user": user.public() if user else None}

    @app.get("/api/health")
    def health() -> dict[str, str]:
        workspace = current_workspace()
        return {"status": "ok", "workspace": workspace.project.name}

    @app.get("/api/workspaces")
    def workspaces_index() -> dict:
        return {"workspaces": list_workspaces()}

    @app.post("/api/workspaces")
    def create_workspace_route(request: CreateWorkspaceRequest) -> dict:
        return create_workspace(request)

    @app.get("/api/workspaces/{workspace_id}")
    def workspace_detail(workspace_id: str) -> dict:
        try:
            return registry_workspace_payload(workspace_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace not found") from None

    @app.post("/api/workspaces/{workspace_id}/analyze-text")
    def analyze_workspace_text(workspace_id: str, request: WritingTextRequest) -> dict:
        try:
            return analyze_text(workspace_id, request)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace not found") from None

    @app.post("/api/workspaces/{workspace_id}/writings")
    def create_workspace_writing(workspace_id: str, request: CreateWritingRequest) -> dict:
        try:
            return create_writing(workspace_id, request)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace not found") from None

    @app.post("/api/workspaces/{workspace_id}/writings/current-episode")
    def generate_current_episode_route(workspace_id: str, request: NextEpisodeRequest) -> dict:
        try:
            return _ai_call(generate_next_episode, workspace_id, request, codex_service=service)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None

    @app.post("/api/workspaces/{workspace_id}/writings/next-episode")
    def generate_next_episode_route(workspace_id: str, request: NextEpisodeRequest) -> dict:
        try:
            return _ai_call(generate_next_episode, workspace_id, request, codex_service=service)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None

    @app.post("/api/workspaces/{workspace_id}/writings/{writing_id}/paragraph-edit")
    def edit_workspace_writing_paragraph(workspace_id: str, writing_id: str, request: ParagraphEditRequest) -> dict:
        try:
            return edit_writing_paragraph(workspace_id, writing_id, request)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace, writing, or paragraph not found") from None

    @app.post("/api/workspaces/{workspace_id}/writings/{writing_id}/ai-edit")
    def edit_workspace_writing_with_ai(workspace_id: str, writing_id: str, request: WritingAiEditRequest) -> dict:
        try:
            return _ai_call(edit_writing_with_ai, workspace_id, writing_id, request, codex_service=service)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None

    @app.post("/api/workspaces/{workspace_id}/writings/{writing_id}/ontology-extract")
    def extract_workspace_writing_ontology(workspace_id: str, writing_id: str, request: WritingOntologyExtractRequest) -> dict:
        try:
            return _ai_call(extract_ontology_from_writing, workspace_id, writing_id, request, codex_service=service)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None

    @app.get("/api/workspaces/{workspace_id}/writings/{writing_id}/consistency-check")
    def check_workspace_writing_consistency(workspace_id: str, writing_id: str) -> dict:
        try:
            return check_writing_consistency(workspace_id, writing_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None

    @app.put("/api/workspaces/{workspace_id}/story-hooks/{hook_id}")
    def update_workspace_story_hook(workspace_id: str, hook_id: str, request: StoryHookUpdateRequest) -> dict:
        try:
            return update_story_hook(workspace_id, hook_id, request)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace, story hook, or status not found") from None

    @app.post("/api/workspaces/{workspace_id}/ontology-agent/chat")
    def chat_workspace_ontology_agent(workspace_id: str, request: OntologyAgentChatRequest) -> dict:
        try:
            return _ai_call(chat_about_ontology, workspace_id, request, codex_service=service)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace not found") from None

    @app.put("/api/workspaces/{workspace_id}/writings/{writing_id}")
    def update_workspace_writing(workspace_id: str, writing_id: str, request: UpdateWritingRequest) -> dict:
        try:
            return update_writing(workspace_id, writing_id, request)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None

    @app.delete("/api/workspaces/{workspace_id}/writings/{writing_id}")
    def delete_workspace_writing(workspace_id: str, writing_id: str) -> dict:
        try:
            return delete_writing(workspace_id, writing_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or writing not found") from None
        except DeleteRefusedError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.delete("/api/workspaces/{workspace_id}")
    def delete_workspace_route(workspace_id: str) -> dict:
        try:
            return delete_workspace(workspace_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace not found") from None
        except DeleteRefusedError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None

    @app.post("/api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}/{action}")
    def decide_workspace_ontology_candidate(workspace_id: str, candidate_id: str, action: str) -> dict:
        status_by_action = {"approve": "approved", "reject": "rejected", "reopen": "pending"}
        if action not in status_by_action:
            raise HTTPException(status_code=404, detail="candidate action not found")
        try:
            return decide_ontology_candidate(workspace_id, candidate_id, status_by_action[action])
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or candidate not found") from None

    @app.put("/api/workspaces/{workspace_id}/ontology-candidates/{candidate_id}")
    def update_workspace_ontology_candidate(workspace_id: str, candidate_id: str, request: dict) -> dict:
        status = str(request.get("status", ""))
        if status not in {"approved", "rejected", "pending"}:
            raise HTTPException(status_code=404, detail="candidate action not found")
        try:
            return decide_ontology_candidate(workspace_id, candidate_id, status)
        except KeyError:
            raise HTTPException(status_code=404, detail="workspace or candidate not found") from None

    @app.get("/api/workspace")
    def workspace_payload() -> dict:
        if use_registry:
            return registry_workspace_payload("royal-mystery")
        return build_workspace_payload(load_workspace())

    @app.get("/api/scenes/{scene_id}/validation")
    def scene_validation(scene_id: str) -> dict:
        workspace = current_workspace()
        if scene_id not in workspace.scenes:
            raise HTTPException(status_code=404, detail="scene not found")
        return {"scene_id": scene_id, "issues": workspace.validate_scene(scene_id)}

    @app.get("/api/ai/codex/status")
    def codex_status() -> dict:
        return service.status().model_dump()

    @app.post("/api/ai/generate")
    def codex_generate(request: CodexGenerateRequest) -> dict:
        workspace = current_workspace(request.workspace_id)
        result = _ai_call(service.generate, request, workspace=workspace)
        return result.model_dump()

    @app.post("/api/ai/workspaces/design")
    def ai_workspace_design(request: WorkspaceDesignRequest) -> dict:
        result = _ai_call(service.generate_workspace_design, request)
        return result.model_dump()

    @app.post("/api/ai/workspaces/chat")
    def ai_workspace_chat(request: WorkspaceChatRequest) -> dict:
        if use_registry:
            registry = build_workspace_registry()
            if request.workspace_id not in registry:
                raise HTTPException(status_code=404, detail="workspace not found")
            workspace = current_workspace(request.workspace_id)
        else:
            workspace = current_workspace()
        result = _ai_call(service.chat_about_workspace, request, workspace=workspace)
        return result.model_dump()

    @app.post("/api/ai/workflows/scene")
    def scene_workflow(request: SceneWorkflowRequest) -> dict:
        workspace = current_workspace(request.workspace_id)
        if request.scene_id not in workspace.scenes:
            raise HTTPException(status_code=404, detail="scene not found")
        result = _ai_call(service.generate_scene_workflow, request, workspace=workspace)
        return result.model_dump()

    @app.post("/api/ai/workflows/market-writing")
    def market_writing_workflow(request: MarketWritingWorkflowRequest) -> dict:
        if use_registry:
            registry = build_workspace_registry()
            if request.workspace_id not in registry:
                raise HTTPException(status_code=404, detail="workspace not found")
            workspace = current_workspace(request.workspace_id)
            writings = registry_workspace_payload(request.workspace_id).get("writings", [])
            if not any(item.get("id") == request.episode_id for item in writings):
                raise HTTPException(status_code=404, detail="episode not found")
        else:
            workspace = current_workspace()
        result = _ai_call(service.generate_market_writing_workflow, request, workspace=workspace)
        return result.model_dump()

    return app


def _ai_call(fn, *args, **kwargs):
    """Run an AI-backed operation and turn AI failures into a readable 503."""
    try:
        return fn(*args, **kwargs)
    except (HTTPException, KeyError):
        raise
    except StaleRevisionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=_ai_error_message(exc)) from exc


def _ai_error_message(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code in (401, 403):
            return "AI 인증이 만료됐거나 API 키가 맞지 않아요. 서버의 AI 설정(OPENAI_API_KEY 또는 Hermes 로그인)을 확인해 주세요."
        return f"AI 서버가 요청을 처리하지 못했어요 (HTTP {exc.response.status_code}). 잠시 후 다시 시도해 주세요."
    if isinstance(exc, httpx.HTTPError):
        return "AI 서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."
    if isinstance(exc, ValueError):
        return "AI 응답을 해석하지 못했어요. 다시 시도해 주세요."
    return f"AI를 사용할 수 없어요: {exc}"


_PUBLIC_PATHS = ("/login", "/static/", "/api/auth/", "/api/health")


class SessionMiddleware:
    """Resolves the session cookie and runs the request as that user's data store."""

    def __init__(self, app, *, require_login: bool) -> None:
        self.app = app
        self.require_login = require_login

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        user = user_for_session(request.cookies.get(SESSION_COOKIE)) if self.require_login else None
        scope["plotforge_user"] = user
        path = scope.get("path", "")
        if self.require_login and user is None and not path.startswith(_PUBLIC_PATHS):
            if path.startswith("/api/"):
                response = JSONResponse(status_code=401, content={"detail": "로그인이 필요해요. 다시 로그인해 주세요."})
            else:
                response = RedirectResponse("/login", status_code=303)
            await response(scope, receive, send)
            return
        token = set_current_user(user.id if user else None)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_user(token)


def _client_address(request: Request) -> str:
    # Nginx Proxy Manager appends the address it saw to X-Forwarded-For, so the last entry is the
    # one a client cannot forge; anything earlier in the header came from the client itself.
    forwarded = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if forwarded:
        return forwarded[-1]
    return request.client.host if request.client else "unknown"


def _is_https(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded == "https"


def _configured_workspace_path() -> Path | None:
    raw = os.environ.get("PLOTFORGE_WORKSPACE_JSON")
    if not raw:
        return DEFAULT_WORKSPACE_PATH if DEFAULT_WORKSPACE_PATH.exists() else None
    return Path(raw)


def _load_workspace(path: Path | None) -> StoryWorkspace:
    if path and path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        return StoryWorkspace.model_validate(payload)
    return build_demo_workspace()


app = create_app()
