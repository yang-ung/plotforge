from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from plotforge.codex import (
    CodexGenerateRequest,
    CodexService,
    PlotForgeCodexService,
    SceneWorkflowRequest,
)
from plotforge.ontology import StoryWorkspace, build_demo_workspace

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_WORKSPACE_PATH = BASE_DIR / "data" / "demo_workspace.json"


def create_app(
    *,
    workspace_json_path: str | Path | None = None,
    codex_service: CodexService | None = None,
) -> FastAPI:
    app = FastAPI(title="PlotForge", version="0.1.0")
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    configured_path = Path(workspace_json_path) if workspace_json_path else _configured_workspace_path()
    service = codex_service or PlotForgeCodexService()

    @lru_cache(maxsize=1)
    def load_workspace() -> StoryWorkspace:
        return _load_workspace(configured_path)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        workspace = load_workspace()
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "project_name": "PlotForge",
                "page_title": "Story Ontology Workspace",
                "workspace_name": workspace.project.name,
            },
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        workspace = load_workspace()
        return {"status": "ok", "workspace": workspace.project.name}

    @app.get("/api/workspace")
    def workspace_payload() -> dict:
        workspace = load_workspace()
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

    @app.get("/api/scenes/{scene_id}/validation")
    def scene_validation(scene_id: str) -> dict:
        workspace = load_workspace()
        if scene_id not in workspace.scenes:
            raise HTTPException(status_code=404, detail="scene not found")
        return {"scene_id": scene_id, "issues": workspace.validate_scene(scene_id)}

    @app.get("/api/ai/codex/status")
    def codex_status() -> dict:
        return service.status().model_dump()

    @app.post("/api/ai/generate")
    def codex_generate(request: CodexGenerateRequest) -> dict:
        workspace = load_workspace()
        result = service.generate(request, workspace=workspace)
        return result.model_dump()

    @app.post("/api/ai/workflows/scene")
    def scene_workflow(request: SceneWorkflowRequest) -> dict:
        workspace = load_workspace()
        if request.scene_id not in workspace.scenes:
            raise HTTPException(status_code=404, detail="scene not found")
        result = service.generate_scene_workflow(request, workspace=workspace)
        return result.model_dump()

    return app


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
