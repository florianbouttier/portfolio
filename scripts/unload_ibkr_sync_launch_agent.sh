#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
SYNC_LABEL="io.florianbouttier.portfolio.ibkr-sync"
SYNC_PLIST="$LAUNCH_AGENTS_DIR/$SYNC_LABEL.plist"

if [[ -f "$SYNC_PLIST" ]]; then
  launchctl bootout "gui/$UID_VALUE" "$SYNC_PLIST" >/dev/null 2>&1 || true
fi

echo "IBKR sync launch agent is stopped."
