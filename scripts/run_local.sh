#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BACKEND_HOST="${BACKEND_HOST:-0.0.0.0}"
BACKEND_PORT="${BACKEND_PORT:-8001}"
FRONTEND_HOST="${FRONTEND_HOST:-0.0.0.0}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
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

cleanup() {
  trap - INT TERM EXIT
  jobs -pr | xargs kill 2>/dev/null || true
}

trap cleanup INT TERM EXIT

echo "Starting backend on http://$BACKEND_HOST:$BACKEND_PORT"
(
  cd "$ROOT_DIR/backend"
  exec "../$PYBIN" -m uvicorn app.main:app --reload --host "$BACKEND_HOST" --port "$BACKEND_PORT"
) &

echo "Starting frontend on http://$FRONTEND_HOST:$FRONTEND_PORT"
(
  cd "$ROOT_DIR/frontend"
  export PATH="$NODE_BIN_DIR:$PATH"
  export VITE_DEV_BACKEND_URL="http://127.0.0.1:$BACKEND_PORT"
  exec "$NPM" run dev -- --host "$FRONTEND_HOST" --port "$FRONTEND_PORT"
) &

wait
