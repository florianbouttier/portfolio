#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ALPHARANK_REPO="${ALPHARANK_REPO:-"$ROOT_DIR/../alpharank"}"
RESEARCH_RUN="${ALPHARANK_RESEARCH_RUN:-legacy_ema_alpha_central_20260727}"
SOURCE_DIR="$ALPHARANK_REPO/outputs/research_dashboard/$RESEARCH_RUN"
SOURCE_REPORT="${ALPHARANK_RESEARCH_CENTER_SOURCE:-"$SOURCE_DIR/html/alpharank_research_center.html"}"
SOURCE_MANIFEST="${ALPHARANK_RESEARCH_MANIFEST_SOURCE:-"$SOURCE_DIR/manifest.json"}"
TARGET_DIR="$ROOT_DIR/frontend/public/research"

if [[ ! -f "$SOURCE_REPORT" ]]; then
  echo "Missing AlphaRank research report: $SOURCE_REPORT" >&2
  echo "Generate it from the AlphaRank repository first." >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"
cp "$SOURCE_REPORT" "$TARGET_DIR/alpharank_research_center.html"

if [[ -f "$SOURCE_MANIFEST" ]]; then
  cp "$SOURCE_MANIFEST" "$TARGET_DIR/alpharank_research_manifest.json"
fi

echo "AlphaRank research center synchronized in frontend/public/research"
