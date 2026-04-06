#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
HEALTHCHECK_LABEL="io.florianbouttier.portfolio.healthcheck"
HEALTHCHECK_PLIST="$LAUNCH_AGENTS_DIR/$HEALTHCHECK_LABEL.plist"

if [[ ! -f "$HEALTHCHECK_PLIST" ]]; then
  echo "Missing healthcheck launch agent: $HEALTHCHECK_PLIST"
  echo "Run: make prod-healthcheck-install-launchd"
  exit 1
fi

launchctl bootout "gui/$UID_VALUE" "$HEALTHCHECK_PLIST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$UID_VALUE" "$HEALTHCHECK_PLIST"
launchctl kickstart -k "gui/$UID_VALUE/$HEALTHCHECK_LABEL"

echo "Healthcheck launch agent is loaded and started."
