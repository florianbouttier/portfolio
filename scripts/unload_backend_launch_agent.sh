#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
BACKEND_LABEL="io.florianbouttier.portfolio.backend"
BACKEND_PLIST="$LAUNCH_AGENTS_DIR/$BACKEND_LABEL.plist"

if [[ -f "$BACKEND_PLIST" ]]; then
  launchctl bootout "gui/$UID_VALUE" "$BACKEND_PLIST" >/dev/null 2>&1 || true
fi

echo "Backend launch agent is stopped."
