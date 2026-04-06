#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
HEALTHCHECK_LABEL="io.florianbouttier.portfolio.healthcheck"
HEALTHCHECK_PLIST="$LAUNCH_AGENTS_DIR/$HEALTHCHECK_LABEL.plist"

if [[ -f "$HEALTHCHECK_PLIST" ]]; then
  launchctl bootout "gui/$UID_VALUE" "$HEALTHCHECK_PLIST" >/dev/null 2>&1 || true
fi

echo "Healthcheck launch agent is stopped."
