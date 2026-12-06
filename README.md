# PlotForge

PlotForge helps fiction writers catch continuity errors by checking what a viewpoint character can know in each chapter.

![Terminal recording of PlotForge flagging Mara's early reveal in chapter two and clearing the same reveal in chapter five](docs/media/scene-validation.gif)

*The Tide Ledger* · Offline terminal recording, 13 seconds. Both results come from the running scene-validation API.

**Stack** · Python 3.11+, FastAPI, Pydantic, Jinja2, vanilla JavaScript, SQLite. Optional text generation uses HTTPX and a Responses-compatible provider.

## What It Does

The Korean-language writing desk keeps episodes alongside a story’s characters, factions, places, relationships and events. A scene specifies its chapter, participants, viewpoint and the facts it reveals. PlotForge can then answer a narrow editorial question with a specific scene and fact attached to its answer.

## Why I Built It

A note saying “Mara knows the lantern signal” leaves out the detail that matters during revision. **When did she learn it?** If a scene moves earlier in the book, a perfectly accurate character note can still produce a continuity error. PlotForge gives knowledge a holder and a chapter range so the writer can check that edit.

## Key Features

- **Episode editor.** Save a manuscript with a change note, reopen it and inspect earlier versions.
- **Chapter-aware continuity.** Check a scene’s declared reveals against its viewpoint character’s knowledge. A separate rule flags participants recorded as dead by that chapter.
- **Setting review.** Inspect proposed changes to the story world, approve or reject them, and reopen a decision. Approved notes become available as context for later AI requests.
- **Scene drafting.** An optional provider can generate prose. The scene workflow requests a plan and a draft, checks suggested reveals locally, then gives the findings to the review step.
- **Revision previews.** Review a proposed edit before applying it. The editor sends the base revision so the server can reject a stale preview.

## Demo

Mara learns that the east lantern marks safe water in chapter 5. Two scenes declare that same reveal from her viewpoint.

| Scene | Chapter | Actual API result |
| --- | ---: | --- |
| `quay` | 2 | `pov_knowledge_leak` for `mara`, with the fact and chapter |
| `crossing` | 5 | `issues: []` |

The recording above shows two live HTTP requests to the local server. The opening summary comes from the same fictional workspace the server loaded. The validator compares exact fact strings in structured scene data. A sentence typed into the editor alone does not declare a reveal. [Demo input](docs/demo/tide-ledger.json)

![PlotForge writing desk showing a saved fictional ferry scene, the episode list, revision history and scene tools](docs/media/writing-desk.png)

*The same fictional setting in a separate editor session.* This screenshot shows a manually entered episode saved as revision 2 in the browser.

## Architecture

```mermaid
flowchart TD
    UI["Writing desk · Jinja2 and JavaScript"] --> API["FastAPI routes and session middleware"]
    API --> Registry["Owner's workspaces and manuscript revisions"]
    Registry --> DB[("SQLite · current data and history")]
    API --> Scene["Scene with chapter, viewpoint and reveals"]
    Scene --> Rules["Match active knowledge and check death events"]
    Rules --> Issues["Issue codes, scene IDs and chapters"]
    Registry --> Context["Selected manuscript and approved setting notes"]
    Context --> AI["Optional model call · draft or revise"]
    AI --> Preview["Revision preview"]
    Preview -->|Writer applies edit| Registry
```

The writing desk reads the workspace registry. The standalone validation route can instead load a workspace from JSON, which lets a writer replay a scene check with a small fixture. [Routes](plotforge/app.py) · [Story model and rules](plotforge/ontology.py)

## Technical Highlights

- **Time is part of a fact.** Knowledge and relationships use inclusive chapter bounds. An open end means the fact stays active. Different characters can know the same fact at different times. [Story model](plotforge/ontology.py)
- **The writer controls revisions.** Applying the body from a reviewed preview reuses that text. A later save changes the revision and can invalidate the preview. [Workspace operations](plotforge/workspaces.py) · [Regression tests](tests/test_workspaces.py)
- **Generation has a traceable boundary.** The provider adapter sends a streamed Responses request and assembles the text. For scene generation, Pydantic parses it into a title, summary, prose draft and suggested reveals. Automated endpoint tests inject a stub service. [Provider adapter](plotforge/codex.py) · [Generation tests](tests/test_codex.py)
- **Saved work has a recovery path.** With storage configured, SQLite keeps an owner’s current workspace payload and spaced history snapshots. Saves also trigger a daily database backup. [Storage](plotforge/storage.py) · [History utility](scripts/restore_history.py)

## Getting Started

From a checkout, create a clean virtual environment with Python 3.11 or newer. These commands use a POSIX shell.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

Start the local demo with a fresh home directory and a separate data directory. The clean environment keeps the demo independent of existing provider accounts.

```sh
demo_home=$(mktemp -d)
env -i HOME="$demo_home" PATH="$PWD/.venv/bin:/usr/bin:/bin" \
  PLOTFORGE_CUSTOM_WORKSPACES_PATH="$demo_home/data/workspaces.json" \
  PLOTFORGE_WORKSPACE_JSON="$PWD/docs/demo/tide-ledger.json" \
  .venv/bin/python -m uvicorn plotforge.app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` for the writing desk and its built-in workspaces. In a second terminal, replay the JSON fixture against the validation API.

```sh
curl -fsS http://127.0.0.1:8000/api/scenes/quay/validation
curl -fsS http://127.0.0.1:8000/api/scenes/crossing/validation
```

To run the tests from the checkout, use `.venv/bin/python -m pytest -q`.

## Project Status

Version 0.1.0. Local verification on Python 3.12 covered a clean install, server startup, both scene checks, a browser save and reload, and the manuscript consistency panel. All 95 tests passed with one dependency deprecation warning. A separate offline check passed two simulated text deltas through the production provider adapter and recovered the expected scene draft. Live model output quality and deployment were outside this run.

## License and Privacy

This repository currently includes no license file. The demo uses fictional characters and original sample prose. Local single-user mode runs without a login. If enabled, the AI integration sends selected manuscript and setting context to the configured provider. Separate accounts use owner-scoped storage and share the server’s provider connection. [Account handling](plotforge/auth.py) · [Provider requests](plotforge/codex.py)
