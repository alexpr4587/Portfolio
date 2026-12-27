#!/usr/bin/env bash
# Daily heartbeat: write heartbeat.json with today's date + status ok,
# commit only that file, and push to origin/main (GitHub contribution graph).
# Installed in crontab at 0 13 * * * on this server. Safe to run manually;
# a second run on the same day is a no-op. Uncommitted work in other files
# is never staged or committed by this script.
set -euo pipefail
export PATH="/usr/local/bin:/usr/bin:/bin:${PATH:-}"

REPO_DIR="/home/alex/TRADING/Portfolio"
EMAIL="alexanderlarshelmich@gmail.com"
FILE="heartbeat.json"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] $*"; }

exec 9>/tmp/portfolio_heartbeat.lock
if ! flock -n 9; then
    log "another heartbeat run is already in progress, exiting"
    exit 0
fi

cd "$REPO_DIR"
git config user.email "$EMAIL"

# Fast-forward to origin if the tree is clean, so someone else's push from
# another machine does not strand today's commit as non-fast-forward.
git fetch origin main 2>&1 | sed 's/^/fetch: /' || log "WARNING: git fetch failed (offline?) - continuing with local state"
if git diff --quiet && git diff --cached --quiet && [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main 2>/dev/null)" ]; then
    if git merge --ff-only origin/main >/dev/null 2>&1; then
        log "fast-forwarded to origin/main"
    else
        log "WARNING: could not fast-forward (diverged?) - will rebase after commit"
    fi
fi

TODAY="$(date +%F)"
printf '{"date":"%s","status":"ok"}\n' "$TODAY" > "$FILE"

if git diff --quiet -- "$FILE" && git ls-files --error-unmatch "$FILE" >/dev/null 2>&1; then
    log "heartbeat already up to date for $TODAY, nothing to commit"
else
    git add -- "$FILE"
    if git diff --cached --quiet -- "$FILE"; then
        log "heartbeat unchanged for $TODAY, nothing to commit"
    else
        git commit -q -m "chore: daily heartbeat $TODAY" -- "$FILE"
        log "committed heartbeat for $TODAY"
    fi
fi

if ! git push origin main 2>&1 | sed 's/^/push: /'; then
    log "push rejected, rebasing onto origin/main and retrying"
    git pull --rebase --autostash origin main 2>&1 | sed 's/^/pull: /'
    git push origin main 2>&1 | sed 's/^/push: /'
fi
log "done ($TODAY): $(cat "$FILE")"
