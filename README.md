# PlotForge

PlotForge is a story ontology workspace for novel writing. It combines structured entities, timeline-aware knowledge, scene metadata, and validation checks inside a lightweight web UI.

## Features
- character / faction / place / event / scene ontology models
- timeline-aware relation and knowledge queries
- scene validation for dead-character continuity breaks and POV knowledge leaks
- FastAPI backend with a simple browser UI

## Run locally
```bash
python -m pip install -e '.[dev]'
uvicorn plotforge.app:app --reload
```

Open http://127.0.0.1:8000

## Test
```bash
pytest -q
```
