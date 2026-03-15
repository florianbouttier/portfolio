#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

source "$ROOT_DIR/scripts/load_env.sh"

export PATH="$ROOT_DIR/.tools/cloudflared:$PATH"

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared is not installed."
  echo "Run: make install-cloudflared"
  exit 1
fi

if [[ -z "${CLOUDFLARE_TUNNEL_TOKEN:-}" ]]; then
  echo "Missing CLOUDFLARE_TUNNEL_TOKEN."
  echo "Copy .env.prod.example to .env.prod and paste the token from the Cloudflare tunnel dashboard."
  exit 1
fi

echo "Starting Cloudflare named tunnel"
exec cloudflared tunnel run --token "$CLOUDFLARE_TUNNEL_TOKEN" --no-autoupdate
