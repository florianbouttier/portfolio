#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${ROOT_DIR}/.tools/cloudflared"
BIN_PATH="${BIN_DIR}/cloudflared"
ARCH="$(uname -m)"

case "$ARCH" in
  arm64)
    DOWNLOAD_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-arm64.tgz"
    ;;
  x86_64)
    DOWNLOAD_URL="https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-darwin-amd64.tgz"
    ;;
  *)
    echo "Unsupported macOS architecture: $ARCH"
    exit 1
    ;;
esac

mkdir -p "$BIN_DIR"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo "Downloading cloudflared for macOS ($ARCH)..."
curl -fsSL "$DOWNLOAD_URL" -o "$TMP_DIR/cloudflared.tgz"
tar -xzf "$TMP_DIR/cloudflared.tgz" -C "$TMP_DIR"
install -m 0755 "$TMP_DIR/cloudflared" "$BIN_PATH"

echo "Installed: $BIN_PATH"
echo "Temporary PATH for this shell:"
echo "export PATH=\"$BIN_DIR:\$PATH\""
