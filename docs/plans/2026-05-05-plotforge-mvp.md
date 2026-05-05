# PlotForge MVP Implementation Plan

**Goal:** Build a standalone PlotForge repository with a minimal FastAPI-powered web UI for authoring and validating story ontology data.

## Scope
- Standalone repo: `/Users/yangd/workspace/PlotForge`
- Backend: FastAPI app with JSON API and root HTML page
- Frontend: simple static dashboard (HTML/CSS/JS) served by FastAPI
- Domain: story ontology entities, scenes, knowledge, relations, scene validation
- Repo setup: git init, private GitHub repo, initial push to origin

## Tasks
1. Write failing backend tests for homepage and API payload/validation behavior.
2. Implement ontology models, demo workspace loader, and scene validation logic.
3. Implement FastAPI routes and static web UI.
4. Run tests, smoke-test the app locally, initialize git, create private GitHub repo, push to origin.
