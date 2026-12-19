#!/usr/bin/env bash
# Install/enable the user service that exposes the dashboard on the tailnet.
set -euo pipefail
cd "$(dirname "$0")/.."

REPO="$(pwd)"
UNIT_SRC="scripts/systemd/portfolio-tailscale-proxy.service"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNIT_DIR"
sed "s|__REPO__|${REPO}|g" "$UNIT_SRC" > "$UNIT_DIR/portfolio-tailscale-proxy.service"
chmod 0644 "$UNIT_DIR/portfolio-tailscale-proxy.service"

systemctl --user daemon-reload
systemctl --user enable --now portfolio-tailscale-proxy.service
systemctl --user --no-pager status portfolio-tailscale-proxy.service | sed -n '1,15p'

ip="$(tailscale ip -4 2>/dev/null | head -n1 || true)"
port="${PORTFOLIO_TS_PORT:-8420}"
if [ -n "$ip" ]; then
  echo
  echo "Tailnet URL: http://${ip}:${port}/  (or http://$(hostname):${port}/ via MagicDNS)"
fi
