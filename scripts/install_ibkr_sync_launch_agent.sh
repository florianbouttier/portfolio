#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
LOG_DIR="$ROOT_DIR/logs"
SYNC_LABEL="io.florianbouttier.portfolio.ibkr-sync"
SYNC_PLIST="$LAUNCH_AGENTS_DIR/$SYNC_LABEL.plist"

mkdir -p "$LAUNCH_AGENTS_DIR" "$LOG_DIR"

cat >"$SYNC_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$SYNC_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$ROOT_DIR/scripts/prod_run_ibkr_sync.sh</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$ROOT_DIR</string>
  <key>RunAtLoad</key>
  <true/>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>6</integer>
    <key>Minute</key>
    <integer>15</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/ibkr-sync.out.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/ibkr-sync.err.log</string>
</dict>
</plist>
EOF

echo "Installed IBKR sync launch agent:"
echo "- $SYNC_PLIST"
echo
echo "Schedule:"
echo "- every day at 06:15 local time"
echo
echo "Next step:"
echo "make prod-ibkr-sync-enable"
