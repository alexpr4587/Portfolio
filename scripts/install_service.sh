#!/usr/bin/env bash
# Install/enable the user service that runs the dashboard on 127.0.0.1:8420.
set -euo pipefail
cd "$(dirname "$0")/.."

REPO="$(pwd)"
UNIT_SRC="scripts/systemd/portfolio-os.service"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$UNIT_DIR"

# Replace a transient unit of the same name, if present.
systemctl --user stop portfolio-os.service 2>/dev/null || true

sed "s|__REPO__|${REPO}|g" "$UNIT_SRC" > "$UNIT_DIR/portfolio-os.service"
chmod 0644 "$UNIT_DIR/portfolio-os.service"

systemctl --user daemon-reload
systemctl --user enable --now portfolio-os.service
systemctl --user --no-pager status portfolio-os.service | sed -n '1,12p'
