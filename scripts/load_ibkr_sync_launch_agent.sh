#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
SYNC_LABEL="io.florianbouttier.portfolio.ibkr-sync"
SYNC_PLIST="$LAUNCH_AGENTS_DIR/$SYNC_LABEL.plist"

if [[ ! -f "$SYNC_PLIST" ]]; then
  echo "Missing IBKR sync launch agent: $SYNC_PLIST"
  echo "Run: make prod-ibkr-sync-install-launchd"
  exit 1
fi

launchctl bootout "gui/$UID_VALUE" "$SYNC_PLIST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$UID_VALUE" "$SYNC_PLIST"
launchctl kickstart -k "gui/$UID_VALUE/$SYNC_LABEL"

echo "IBKR sync launch agent is loaded and started."
