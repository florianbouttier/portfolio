#!/usr/bin/env bash
set -euo pipefail

PORT="${FRONTEND_PORT:-5173}"
URL="${TUNNEL_URL:-http://127.0.0.1:${PORT}}"

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared is not installed."
  echo "Run: ./scripts/install_cloudflared_macos.sh"
  exit 1
fi

echo "Opening Cloudflare Quick Tunnel for ${URL}"
exec cloudflared tunnel --url "$URL"
