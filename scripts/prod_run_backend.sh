#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

source "$ROOT_DIR/scripts/load_env.sh"

BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8001}"
VENV="${VENV:-.venv}"
PYBIN="${PYBIN:-$VENV/bin/python}"
FRONTEND_DIST_DIR="${FRONTEND_DIST_DIR:-$ROOT_DIR/frontend/dist}"

if [[ "$PYBIN" != /* ]]; then
  PYBIN="$ROOT_DIR/$PYBIN"
fi

if [[ ! -x "$PYBIN" ]]; then
  echo "Missing Python virtualenv at $PYBIN"
  echo "Run: make install"
  exit 1
fi

if [[ ! -f "$FRONTEND_DIST_DIR/index.html" ]]; then
  echo "Missing frontend production build at $FRONTEND_DIST_DIR"
  echo "Run: make prod-build"
  exit 1
fi

echo "Starting production backend on http://$BACKEND_HOST:$BACKEND_PORT"
cd "$ROOT_DIR/backend"
exec "$PYBIN" -m uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" --proxy-headers --forwarded-allow-ips="*"
