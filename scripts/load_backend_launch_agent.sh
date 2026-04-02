#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
BACKEND_LABEL="io.florianbouttier.portfolio.backend"
BACKEND_PLIST="$LAUNCH_AGENTS_DIR/$BACKEND_LABEL.plist"

if [[ ! -f "$BACKEND_PLIST" ]]; then
  echo "Missing backend launch agent: $BACKEND_PLIST"
  echo "Run: make prod-backend-install-launchd"
  exit 1
fi

if ! grep -q "<key>NumberOfFiles</key>" "$BACKEND_PLIST"; then
  echo "Backend launch agent is installed with the old file descriptor limits."
  echo "Run:"
  echo "  make prod-backend-install-launchd"
  echo "  make prod-backend-enable"
  exit 1
fi

launchctl bootout "gui/$UID_VALUE" "$BACKEND_PLIST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$UID_VALUE" "$BACKEND_PLIST"
launchctl kickstart -k "gui/$UID_VALUE/$BACKEND_LABEL"

echo "Backend launch agent is loaded and started."
