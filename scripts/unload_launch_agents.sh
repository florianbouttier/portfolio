#!/usr/bin/env bash
set -euo pipefail

LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
UID_VALUE="$(id -u)"
BACKEND_LABEL="io.florianbouttier.portfolio.backend"
TUNNEL_LABEL="io.florianbouttier.portfolio.tunnel"
BACKEND_PLIST="$LAUNCH_AGENTS_DIR/$BACKEND_LABEL.plist"
TUNNEL_PLIST="$LAUNCH_AGENTS_DIR/$TUNNEL_LABEL.plist"

for PLIST in "$TUNNEL_PLIST" "$BACKEND_PLIST"; do
  if [[ -f "$PLIST" ]]; then
    launchctl bootout "gui/$UID_VALUE" "$PLIST" >/dev/null 2>&1 || true
  fi
done

echo "Production launch agents are stopped."
