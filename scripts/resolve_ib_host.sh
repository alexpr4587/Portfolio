#!/usr/bin/env bash
# Print the current IP of the tapedeck IB Gateway container on its docker network.
set -euo pipefail

for name in tapedeck-ibgateway-1 ibgateway; do
  if docker inspect "$name" >/dev/null 2>&1; then
    ip="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$name")"
    echo "$name -> ${ip:-<none>}"
    echo "Set IB_HOST=$ip in .env (host mode), or use Docker mode with IB_HOST=ibgateway."
    exit 0
  fi
done

echo "No tapedeck ib-gateway container found. Is it running?" >&2
exit 1
