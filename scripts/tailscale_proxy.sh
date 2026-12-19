#!/usr/bin/env bash
# Expose the loopback-only dashboard to your tailnet, without root.
# Listens on the Tailscale IP and forwards to 127.0.0.1:APP_PORT.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

TS_IP="${1:-$(tailscale ip -4 2>/dev/null | head -n1)}"
LISTEN_PORT="${PORTFOLIO_TS_PORT:-${APP_PORT:-8420}}"
TARGET="${PORTFOLIO_TARGET:-127.0.0.1:${APP_PORT:-8420}}"

if [ -z "$TS_IP" ]; then
  echo "Tailscale is not up (no IPv4 address). Retrying later." >&2
  exit 1
fi
if ! command -v socat >/dev/null; then
  echo "socat is required: sudo apt install socat" >&2
  exit 1
fi

echo "Tailscale proxy: ${TS_IP}:${LISTEN_PORT} -> ${TARGET} (tailnet only)"
exec socat "TCP-LISTEN:${LISTEN_PORT},bind=${TS_IP},fork,reuseaddr" "TCP:${TARGET}"
