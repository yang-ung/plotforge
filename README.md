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

To run it on a Mac with accounts on and the AI using your ChatGPT login, log in once with `codex login` (the Codex CLI), then:
```bash
scripts/run_local.sh
```
and open http://127.0.0.1:8790. Data is kept in `./data`. The app reads `~/.codex/auth.json` on every AI call and refreshes the token there when it is about to expire, so it stays in step with the Codex CLI.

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

This deployment expects the existing Docker network named `proxy` so the Nginx Proxy Manager container can reach `plotforge:8000` directly.

To register the reverse-proxy host on the OCI box:
```bash
sudo python3 scripts/register_npm_proxy.py
sudo docker restart npm-app-1
```

That writes a manual proxy include for `pf.rsquared.kr` and forwards it to `plotforge:8000` on the shared Docker `proxy` network.
SSL can be added later in NPM once DNS is live.

## Accounts
With `PLOTFORGE_REQUIRE_LOGIN=1` (set in `docker-compose.yml`) every visitor signs up or logs in at `/login`, and each account gets its own copy of the works and manuscripts.

- Accounts, sessions and every account's works live in one SQLite file, `/app/data/plotforge.db`. Data from the older `custom_workspaces.json` files is moved in the first time it is read; the files are left in place.
- Backups: a copy of the whole database is written once a day to `/app/data/backups/` (last 14 days kept), and each account keeps up to 50 earlier copies of its data, at most one per 10 minutes. To restore from a daily backup, stop the app and copy the file over `plotforge.db`. To roll one account back, use `scripts/restore_history.py` (see the file for steps).
- The first account created inherits the data saved before login existed (`/app/data/custom_workspaces.json`).
- To limit sign-up to people you invite, put `PLOTFORGE_SIGNUP_CODE=<code>` in `/opt/plotforge/.env` on the server; the deploy script keeps that file.
- All accounts share one AI connection. Put `OPENAI_API_KEY=<key>` in `/opt/plotforge/.env` to use an OpenAI API key (optionally `PLOTFORGE_CODEX_MODEL=<model>` to pick the model); without it the server's Hermes ChatGPT login is used, and without that the Codex CLI login in `~/.codex/auth.json` (`PLOTFORGE_CODEX_AUTH_PATH` or `CODEX_HOME` to point elsewhere).
- Five wrong passwords for one email from one address, or twenty failed attempts from one address, pause logins from there for 15 minutes.
- Login cookies are marked `Secure` only over HTTPS, so turn on SSL for `pf.rsquared.kr` in NPM.

Without `PLOTFORGE_REQUIRE_LOGIN` (local `uvicorn`), the app runs single-user with no login.
