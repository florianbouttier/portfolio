#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/logs"
UID_VALUE="$(id -u)"
BACKEND_LABEL="io.florianbouttier.portfolio.backend"
LOCAL_BASE_URL="${LOCAL_BASE_URL:-http://127.0.0.1:${BACKEND_PORT:-8001}}"
PUBLIC_BASE_URL="${PUBLIC_BASE_URL:-https://alpharank.net}"

mkdir -p "$LOG_DIR"

timestamp() {
  date "+%Y-%m-%d %H:%M:%S"
}

log() {
  printf '[%s] %s\n' "$(timestamp)" "$*"
}

curl_body() {
  curl --silent --show-error --fail --location --max-time 20 "$1"
}

check_health() {
  local url="$1"
  local body
  if ! body="$(curl_body "$url")"; then
    return 1
  fi
  [[ "$body" == *'"status":"ok"'* ]]
}

check_public_assets() {
  local html js_asset css_asset
  html="$(curl_body "$PUBLIC_BASE_URL/")" || return 1

  js_asset="$(printf '%s' "$html" | grep -oE '/assets/index-[^"]+\.js' | head -n 1 || true)"
  css_asset="$(printf '%s' "$html" | grep -oE '/assets/index-[^"]+\.css' | head -n 1 || true)"

  if [[ -z "$js_asset" || -z "$css_asset" ]]; then
    log "Public root missing current asset references."
    return 1
  fi

  curl --silent --show-error --fail --location --max-time 20 "$PUBLIC_BASE_URL$js_asset" >/dev/null
  curl --silent --show-error --fail --location --max-time 20 "$PUBLIC_BASE_URL$css_asset" >/dev/null
}

restart_backend() {
  log "Restarting backend launch agent."
  launchctl kickstart -k "gui/$UID_VALUE/$BACKEND_LABEL"
  sleep 4
}

local_ok=true
public_ok=true
assets_ok=true
restarted=false

if ! check_health "$LOCAL_BASE_URL/health"; then
  local_ok=false
  log "Local backend healthcheck failed on $LOCAL_BASE_URL/health."
  restart_backend || true
  restarted=true
  if check_health "$LOCAL_BASE_URL/health"; then
    local_ok=true
    log "Local backend recovered after restart."
  else
    log "Local backend still failing after restart."
  fi
fi

if ! check_health "$PUBLIC_BASE_URL/health"; then
  public_ok=false
  log "Public healthcheck failed on $PUBLIC_BASE_URL/health."
fi

if ! check_public_assets; then
  assets_ok=false
  log "Public root or current frontend assets failed."
fi

if [[ "$local_ok" == true && "$public_ok" == true && "$assets_ok" == true ]]; then
  if [[ "$restarted" == true ]]; then
    log "Healthcheck OK after backend recovery."
  else
    log "Healthcheck OK."
  fi
  exit 0
fi

log "Healthcheck degraded: local=$local_ok public=$public_ok assets=$assets_ok"
exit 1
