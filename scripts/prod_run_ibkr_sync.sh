#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYBIN="$ROOT_DIR/.venv/bin/python"

if [[ ! -x "$PYBIN" ]]; then
  echo "Missing Python virtualenv: $PYBIN"
  exit 1
fi

# Load repo-local secrets used by the IBKR Flex sync.
source "$ROOT_DIR/scripts/load_env.sh"

cd "$ROOT_DIR/backend"
"$PYBIN" scripts/sync_ibkr.py --mode sync
