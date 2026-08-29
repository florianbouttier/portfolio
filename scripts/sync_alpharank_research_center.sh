#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ALPHARANK_REPO="${ALPHARANK_REPO:-"$ROOT_DIR/../alpharank"}"
RESEARCH_RUN="${ALPHARANK_RESEARCH_RUN:-}"
if [[ -z "$RESEARCH_RUN" ]]; then
  SOURCE_REPORT="$(
    find "$ALPHARANK_REPO/outputs/research_dashboard" -maxdepth 3 -type f \
      -path '*/html/alpharank_research_center.html' -print0 \
      | xargs -0 ls -t | head -n 1
  )"
  SOURCE_DIR="$(dirname "$(dirname "$SOURCE_REPORT")")"
else
  SOURCE_DIR="$ALPHARANK_REPO/outputs/research_dashboard/$RESEARCH_RUN"
fi
SOURCE_REPORT="${ALPHARANK_RESEARCH_CENTER_SOURCE:-"${SOURCE_REPORT:-$SOURCE_DIR/html/alpharank_research_center.html}"}"
SOURCE_MANIFEST="${ALPHARANK_RESEARCH_MANIFEST_SOURCE:-"$SOURCE_DIR/manifest.json"}"
SOURCE_SHAP_DIR="${ALPHARANK_RESEARCH_SHAP_SOURCE:-"$SOURCE_DIR/html/shap"}"
SOURCE_COMPARISON_REPORT="${ALPHARANK_STRATEGY_COMPARISON_SOURCE:-"$SOURCE_DIR/html/strategy_comparison.html"}"
SOURCE_COMPARISON_MANIFEST="${ALPHARANK_STRATEGY_COMPARISON_MANIFEST_SOURCE:-"$SOURCE_DIR/html/strategy_comparison_manifest.json"}"
SOURCE_METHODOLOGY_DIR="${ALPHARANK_METHODOLOGY_V2_SOURCE_DIR:-"$ALPHARANK_REPO/outputs/research_dashboard/methodology_v2_approved_20260819/html"}"
SOURCE_METHODOLOGY_REPORT="$SOURCE_METHODOLOGY_DIR/methodology_v2_study.html"
SOURCE_METHODOLOGY_MANIFEST="$SOURCE_METHODOLOGY_DIR/methodology_v2_study_manifest.json"
SOURCE_METHODOLOGY_DOWNLOADS="$SOURCE_METHODOLOGY_DIR/downloads"
SOURCE_REPOSITORY_GUIDE="${ALPHARANK_REPOSITORY_GUIDE_SOURCE:-"$ALPHARANK_REPO/docs/site_repository_guide.md"}"
SOURCE_PERFORMANCE_REPORT="${ALPHARANK_PERFORMANCE_REPORT_SOURCE:-}"
if [[ -z "$SOURCE_PERFORMANCE_REPORT" && -d "$ALPHARANK_REPO/outputs/performance_reports" ]]; then
  SOURCE_PERFORMANCE_REPORT="$(
    find "$ALPHARANK_REPO/outputs/performance_reports" -mindepth 2 -maxdepth 2 \
      -type f -name 'backtest_performance_report.html' \
      | sort \
      | tail -n 1
  )"
fi
SOURCE_PERFORMANCE_MANIFEST="${ALPHARANK_PERFORMANCE_MANIFEST_SOURCE:-"$(dirname "$SOURCE_PERFORMANCE_REPORT")/backtest_performance_report_manifest.json"}"
TARGET_DIR="$ROOT_DIR/frontend/public/research"
TARGET_REPOSITORY_GUIDE="$ROOT_DIR/frontend/src/docs/alpharank-repository-guide.md"
ATTRIBUTION_RUN="${ALPHARANK_ATTRIBUTION_RUN:-}"

if [[ -z "$ATTRIBUTION_RUN" ]]; then
  ATTRIBUTION_RUN="$(
    find "$ALPHARANK_REPO/outputs" -maxdepth 1 -type d -name 'legacy_attribution_*' \
      | sort \
      | tail -n 1
  )"
else
  ATTRIBUTION_RUN="$ALPHARANK_REPO/outputs/$ATTRIBUTION_RUN"
fi

ATTRIBUTION_SOURCE_DIR="$ATTRIBUTION_RUN/html"
ATTRIBUTION_TARGET_DIR="$TARGET_DIR/legacy-attribution"
ATTRIBUTION_FILES=(
  index.html
  ticker_attribution.html
  monthly_attribution.html
  preprocessing_impact.html
  manifest.json
)

if [[ ! -f "$SOURCE_REPORT" ]]; then
  echo "Missing AlphaRank research report: $SOURCE_REPORT" >&2
  echo "Generate it from the AlphaRank repository first." >&2
  exit 1
fi
if [[ ! -f "$SOURCE_SHAP_DIR/manifest.json" ]]; then
  echo "Missing exhaustive monthly SHAP files: $SOURCE_SHAP_DIR" >&2
  exit 1
fi
if [[ ! -f "$SOURCE_COMPARISON_REPORT" || ! -f "$SOURCE_COMPARISON_MANIFEST" ]]; then
  echo "Missing AlphaRank strategy comparison in $SOURCE_DIR/html" >&2
  exit 1
fi
if [[ ! -f "$SOURCE_METHODOLOGY_REPORT" || ! -f "$SOURCE_METHODOLOGY_MANIFEST" ]]; then
  echo "Missing AlphaRank causal-v2 study in $SOURCE_METHODOLOGY_DIR" >&2
  exit 1
fi
if [[ ! -d "$SOURCE_METHODOLOGY_DOWNLOADS" ]]; then
  echo "Missing AlphaRank causal-v2 downloads in $SOURCE_METHODOLOGY_DOWNLOADS" >&2
  exit 1
fi
if [[ ! -f "$SOURCE_REPOSITORY_GUIDE" ]]; then
  echo "Missing AlphaRank repository guide: $SOURCE_REPOSITORY_GUIDE" >&2
  exit 1
fi
if [[ ! -f "$SOURCE_PERFORMANCE_REPORT" || ! -f "$SOURCE_PERFORMANCE_MANIFEST" ]]; then
  echo "Missing AlphaRank performance report or manifest under outputs/performance_reports" >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"
cp "$SOURCE_REPORT" "$TARGET_DIR/alpharank_research_center.html"
cp "$SOURCE_COMPARISON_REPORT" "$TARGET_DIR/strategy_comparison.html"
cp "$SOURCE_COMPARISON_MANIFEST" "$TARGET_DIR/strategy_comparison_manifest.json"
cp "$SOURCE_METHODOLOGY_REPORT" "$TARGET_DIR/methodology_v2_study.html"
cp "$SOURCE_METHODOLOGY_MANIFEST" "$TARGET_DIR/methodology_v2_study_manifest.json"
cp "$SOURCE_PERFORMANCE_REPORT" "$TARGET_DIR/backtest_performance_report.html"
cp "$SOURCE_PERFORMANCE_MANIFEST" "$TARGET_DIR/backtest_performance_report_manifest.json"
mkdir -p "$TARGET_DIR/downloads"
cp "$SOURCE_METHODOLOGY_DOWNLOADS"/*.csv "$TARGET_DIR/downloads/"
cp "$SOURCE_REPOSITORY_GUIDE" "$TARGET_REPOSITORY_GUIDE"
mkdir -p "$TARGET_DIR/shap"
cp "$SOURCE_SHAP_DIR"/*.json.gz "$SOURCE_SHAP_DIR/manifest.json" "$TARGET_DIR/shap/"

if [[ -f "$SOURCE_MANIFEST" ]]; then
  cp "$SOURCE_MANIFEST" "$TARGET_DIR/alpharank_research_manifest.json"
fi

if [[ -z "$ATTRIBUTION_RUN" ]]; then
  echo "Missing AlphaRank Legacy attribution output under $ALPHARANK_REPO/outputs" >&2
  exit 1
fi

for report_file in "${ATTRIBUTION_FILES[@]}"; do
  if [[ ! -f "$ATTRIBUTION_SOURCE_DIR/$report_file" ]]; then
    echo "Missing AlphaRank Legacy attribution file: $ATTRIBUTION_SOURCE_DIR/$report_file" >&2
    exit 1
  fi
done

mkdir -p "$ATTRIBUTION_TARGET_DIR"
cp "${ATTRIBUTION_FILES[@]/#/$ATTRIBUTION_SOURCE_DIR/}" "$ATTRIBUTION_TARGET_DIR/"

echo "AlphaRank research center synchronized in frontend/public/research"
echo "AlphaRank causal-v2 study synchronized from $SOURCE_METHODOLOGY_DIR"
echo "AlphaRank performance report synchronized from $SOURCE_PERFORMANCE_REPORT"
echo "Legacy attribution synchronized from $ATTRIBUTION_SOURCE_DIR"
echo "AlphaRank repository guide synchronized in frontend/src/docs"
