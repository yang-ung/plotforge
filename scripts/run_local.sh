#!/usr/bin/env bash
# Run PlotForge on this computer with accounts on, using the ChatGPT login from `codex login`.
# Data goes to ./data next to this repo. Usage: scripts/run_local.sh  (PORT=8790 by default)
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x .venv/bin/uvicorn ]; then
  PY="${PYTHON:-$(command -v python3.12 || command -v python3.11 || command -v python3)}"
  "$PY" -m venv .venv
  .venv/bin/pip install -q -e .
fi

mkdir -p data
export PLOTFORGE_REQUIRE_LOGIN="${PLOTFORGE_REQUIRE_LOGIN:-1}"
export PLOTFORGE_CUSTOM_WORKSPACES_PATH="${PLOTFORGE_CUSTOM_WORKSPACES_PATH:-$PWD/data/custom_workspaces.json}"
export PLOTFORGE_DB_PATH="${PLOTFORGE_DB_PATH:-$PWD/data/plotforge.db}"

exec .venv/bin/uvicorn plotforge.app:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8790}"
