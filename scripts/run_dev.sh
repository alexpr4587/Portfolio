#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — check IB_HOST/IB_PORT."
fi

# Load APP_HOST/APP_PORT (and friends) from .env for this shell.
set -a
# shellcheck disable=SC1091
. ./.env
set +a

HOST="${APP_HOST:-127.0.0.1}"
PORT="${APP_PORT:-8420}"

echo "Portfolio OS → http://${HOST}:${PORT}"
cd backend
exec python3 -m uvicorn app.main:app --host "$HOST" --port "$PORT"
