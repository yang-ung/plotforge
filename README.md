# PlotForge

PlotForge is a story ontology workspace for novel writing. It combines structured entities, timeline-aware knowledge, scene metadata, and validation checks inside a lightweight web UI.

## Features
- character / faction / place / event / scene ontology models
- timeline-aware relation and knowledge queries
- scene validation for dead-character continuity breaks and POV knowledge leaks
- FastAPI backend with a simple browser UI
- OCI-friendly Docker deployment on localhost reverse-proxied by Nginx Proxy Manager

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

## Docker
```bash
docker compose up --build
```

App will bind to `127.0.0.1:8781` on the host by default.

## OCI deployment
```bash
chmod +x scripts/deploy_oci.sh
TARGET_DIR=/opt/plotforge PORT=8781 ./scripts/deploy_oci.sh
```

To register the Nginx Proxy Manager host on the OCI box:
```bash
python3 scripts/register_npm_proxy.py
sudo docker restart npm-app-1
```

That creates or updates an HTTP proxy host for `pf.rsqaured.kr` pointing to `127.0.0.1:8781`.
SSL can be added later in NPM once DNS is live.
