#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
LOG_DIR="$ROOT_DIR/logs"
HEALTHCHECK_LABEL="io.florianbouttier.portfolio.healthcheck"
HEALTHCHECK_PLIST="$LAUNCH_AGENTS_DIR/$HEALTHCHECK_LABEL.plist"

mkdir -p "$LAUNCH_AGENTS_DIR" "$LOG_DIR"

cat >"$HEALTHCHECK_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$HEALTHCHECK_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$ROOT_DIR/scripts/prod_healthcheck.sh</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$ROOT_DIR</string>
  <key>RunAtLoad</key>
  <true/>
  <key>StartInterval</key>
  <integer>300</integer>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/healthcheck.out.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/healthcheck.err.log</string>
</dict>
</plist>
EOF

echo "Installed healthcheck launch agent:"
echo "- $HEALTHCHECK_PLIST"
echo
echo "Schedule:"
echo "- every 5 minutes"
echo
echo "Next step:"
echo "make prod-healthcheck-enable"
