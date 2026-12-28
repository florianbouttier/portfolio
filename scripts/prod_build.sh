#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

VENV="${VENV:-.venv}"
PYBIN="${PYBIN:-$VENV/bin/python}"
NODE_BIN_DIR="${NODE_BIN_DIR:-$ROOT_DIR/.tools/node/bin}"
NPM="${NPM:-npm}"

if [[ ! -x "$PYBIN" ]]; then
  echo "Missing Python virtualenv at $PYBIN"
  echo "Run: make install"
  exit 1
fi

if [[ ! -d "$ROOT_DIR/frontend/node_modules" ]]; then
  echo "Missing frontend dependencies in frontend/node_modules"
  echo "Run: make install"
  exit 1
fi

echo "Building frontend bundle for production"
"$ROOT_DIR/scripts/sync_alpharank_research_center.sh"
(
  cd "$ROOT_DIR/frontend"
  export PATH="$NODE_BIN_DIR:$PATH"
  exec "$NPM" run build -- --emptyOutDir=false
)

"$PYBIN" "$ROOT_DIR/scripts/sync_alpharank_portal.py"
