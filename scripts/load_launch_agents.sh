#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
BACKEND_LABEL="io.florianbouttier.portfolio.backend"
TUNNEL_LABEL="io.florianbouttier.portfolio.tunnel"
BACKEND_PLIST="$LAUNCH_AGENTS_DIR/$BACKEND_LABEL.plist"
TUNNEL_PLIST="$LAUNCH_AGENTS_DIR/$TUNNEL_LABEL.plist"

for PLIST in "$BACKEND_PLIST" "$TUNNEL_PLIST"; do
  if [[ ! -f "$PLIST" ]]; then
    echo "Missing launch agent: $PLIST"
    echo "Run: make prod-install-launchd"
    exit 1
  fi
done

for PLIST in "$BACKEND_PLIST" "$TUNNEL_PLIST"; do
  launchctl bootout "gui/$UID_VALUE" "$PLIST" >/dev/null 2>&1 || true
  launchctl bootstrap "gui/$UID_VALUE" "$PLIST"
done

launchctl kickstart -k "gui/$UID_VALUE/$BACKEND_LABEL"
launchctl kickstart -k "gui/$UID_VALUE/$TUNNEL_LABEL"

echo "Production launch agents are loaded and started."
