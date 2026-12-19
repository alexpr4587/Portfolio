#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

PORT="${APP_PORT:-8420}"
curl -fsS -X POST "http://127.0.0.1:${PORT}/api/sync"
echo
