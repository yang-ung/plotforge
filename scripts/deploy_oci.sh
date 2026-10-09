#!/usr/bin/env bash
set -euo pipefail

TARGET_DIR=${TARGET_DIR:-/opt/plotforge}
PORT=${PORT:-8781}

mkdir -p "$TARGET_DIR"
rsync -av --delete \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  --exclude '.env' \
  ./ "$TARGET_DIR"/

cd "$TARGET_DIR"
docker compose down || true
docker compose build --pull
PORT="$PORT" docker compose up -d
