from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from plotforge.ontology import StoryWorkspace, build_demo_workspace

BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app = FastAPI(title="PlotForge", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "project_name": "PlotForge",
            "page_title": "Story Ontology Workspace",
        },
    )


@app.get("/api/workspace")
def workspace_payload() -> dict:
    workspace = _workspace()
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
    workspace = _workspace()
    if scene_id not in workspace.scenes:
        raise HTTPException(status_code=404, detail="scene not found")
    return {"scene_id": scene_id, "issues": workspace.validate_scene(scene_id)}



def _workspace() -> StoryWorkspace:
    return build_demo_workspace()
