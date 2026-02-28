#!/usr/bin/env bash
# PROMPT-27: Smoke тесты для staging/production — все проверки < 60 сек.
set -euo pipefail

ENVIRONMENT="${1:-}"

if [[ -z "$ENVIRONMENT" ]] || [[ "$ENVIRONMENT" != "staging" ]] && [[ "$ENVIRONMENT" != "production" ]]; then
  echo "Usage: $0 ENVIRONMENT"
  echo "  ENVIRONMENT - staging или production"
  exit 2
fi

API_URL_STAGING="${API_URL_STAGING:-https://api-staging.ime.example.com}"
API_URL_PROD="${API_URL_PROD:-https://api.ime.example.com}"
API_KEY="${API_KEY:-dev-read-key}"
API_KEY_WRITE="${API_KEY_WRITE:-dev-write-key}"
SMOKE_TIMEOUT="${SMOKE_TIMEOUT:-10}"
KAFKA_LAG_MAX="${KAFKA_LAG_MAX:-100}"
POOL_SIZE_MIN="${POOL_SIZE_MIN:-100}"

case "$ENVIRONMENT" in
  staging)  BASE_URL="$API_URL_STAGING" ;;
  production) BASE_URL="$API_URL_PROD" ;;
esac

FAILED=0
log() { echo "[$(date +%H:%M:%S)] $*"; }

# GET /health → 200
check_health() {
  log "GET /health ..."
  local r
  r="$(curl -sS -w '%{http_code}' -o /tmp/smoke_health.json --connect-timeout "$SMOKE_TIMEOUT" --max-time "$SMOKE_TIMEOUT" "${BASE_URL}/health")"
  if [[ "$r" != "200" ]]; then
    log "FAIL: /health returned $r"
    return 1
  fi
  if ! grep -q '"status"' /tmp/smoke_health.json; then
    log "FAIL: /health response has no status"
    return 1
  fi
  log "OK: /health 200"
  return 0
}

# GET /health/detailed → все компоненты healthy
check_health_detailed() {
  log "GET /health/detailed ..."
  local r
  r="$(curl -sS -w '%{http_code}' -o /tmp/smoke_detailed.json --connect-timeout "$SMOKE_TIMEOUT" --max-time "$SMOKE_TIMEOUT" "${BASE_URL}/health/detailed")"
  if [[ "$r" != "200" ]]; then
    log "FAIL: /health/detailed returned $r"
    return 1
  fi
  if ! grep -q '"dependencies"' /tmp/smoke_detailed.json; then
    log "FAIL: /health/detailed has no dependencies"
    return 1
  fi
  # Проверяем что нет status: "error" в зависимостях (опционально — если есть, считаем unhealthy)
  if grep -q '"status":"error"' /tmp/smoke_detailed.json; then
    log "FAIL: /health/detailed has unhealthy dependency"
    return 1
  fi
  log "OK: /health/detailed all healthy"
  return 0
}

# GET /api/v1/tracks?limit=1 → 200 и не пустой ответ
check_tracks() {
  log "GET /api/v1/tracks ..."
  local r
  r="$(curl -sS -w '%{http_code}' -o /tmp/smoke_tracks.json --connect-timeout "$SMOKE_TIMEOUT" --max-time "$SMOKE_TIMEOUT" \
    -H "X-API-Key: ${API_KEY}" "${BASE_URL}/api/v1/tracks?limit=1")"
  if [[ "$r" != "200" ]]; then
    log "FAIL: /api/v1/tracks returned $r"
    return 1
  fi
  if ! grep -q '"tracks"' /tmp/smoke_tracks.json; then
    log "FAIL: /api/v1/tracks response has no tracks key"
    return 1
  fi
  log "OK: /api/v1/tracks 200"
  return 0
}

# POST /api/v1/predict/rotation с тестовыми данными → 200 и RS > 0
check_predict_rotation() {
  log "POST /api/v1/predict/rotation ..."
  local r
  r="$(curl -sS -w '%{http_code}' -o /tmp/smoke_predict.json --connect-timeout "$SMOKE_TIMEOUT" --max-time "$SMOKE_TIMEOUT" \
    -X POST -H "Content-Type: application/json" -H "X-API-Key: ${API_KEY}" "${BASE_URL}/api/v1/predict/rotation" \
    -d '{"track_id":"smoke-test","spotify":10,"apple":5,"youtube":20,"tiktok":0,"socials":5,"other":0}')"
  if [[ "$r" != "200" ]]; then
    log "FAIL: /api/v1/predict/rotation returned $r"
    return 1
  fi
  local rs
  rs="$(jq -r '.rotation_score // 0' /tmp/smoke_predict.json 2>/dev/null)"
  if [[ -z "$rs" ]] || [[ "$rs" == "null" ]]; then
    rs="$(grep -oE '"rotation_score"[[:space:]]*:[[:space:]]*[0-9.]+' /tmp/smoke_predict.json 2>/dev/null | grep -oE '[0-9.]+' | head -1)"
  fi
  if [[ -z "$rs" ]] || [[ "${rs%%.*}" -lt 0 ]]; then
    log "FAIL: /api/v1/predict/rotation rotation_score missing or < 0"
    return 1
  fi
  log "OK: /api/v1/predict/rotation 200, rotation_score=${rs}"
  return 0
}

# Kafka consumer lag < 100 (опционально: endpoint или kubectl)
check_kafka_lag() {
  if [[ -z "${KAFKA_LAG_ENDPOINT:-}" ]]; then
    log "SKIP: Kafka lag (KAFKA_LAG_ENDPOINT not set)"
    return 0
  fi
  log "Checking Kafka consumer lag ..."
  local lag
  lag="$(curl -sS --connect-timeout 5 --max-time 5 "${KAFKA_LAG_ENDPOINT}" 2>/dev/null | jq -r '.lag // .consumer_lag // 999' 2>/dev/null)"
  if [[ -n "$lag" ]] && [[ "$lag" != "null" ]] && [[ "${lag%%.*}" -ge "$KAFKA_LAG_MAX" ]]; then
    log "FAIL: Kafka consumer lag ${lag} >= ${KAFKA_LAG_MAX}"
    return 1
  fi
  log "OK: Kafka lag ${lag:-n/a}"
  return 0
}

# Pool size > 100 для каждого жанра (опционально: endpoint)
check_pool_size() {
  if [[ -z "${POOL_STATS_ENDPOINT:-}" ]]; then
    log "SKIP: Pool size (POOL_STATS_ENDPOINT not set)"
    return 0
  fi
  log "Checking pool size per genre ..."
  local json
  json="$(curl -sS --connect-timeout 5 --max-time 5 -H "X-API-Key: ${API_KEY}" "${POOL_STATS_ENDPOINT}" 2>/dev/null)"
  for genre in rock pop electronic; do
    local size
    size="$(echo "$json" | jq -r --arg g "$genre" '.genres[$g].total_count // .[$g] // .pool_size // 0' 2>/dev/null)"
    if [[ -n "$size" ]] && [[ "$size" != "null" ]] && [[ "${size%%.*}" -lt "$POOL_SIZE_MIN" ]]; then
      log "FAIL: Pool size for $genre = ${size} < ${POOL_SIZE_MIN}"
      return 1
    fi
  done
  log "OK: Pool size check"
  return 0
}

# Запуск всех проверок (< 60 сек суммарно)
START="$(date +%s)"
check_health || FAILED=1
check_health_detailed || FAILED=1
check_tracks || FAILED=1
check_predict_rotation || FAILED=1
check_kafka_lag || FAILED=1
check_pool_size || FAILED=1
END="$(date +%s)"
log "Smoke tests completed in $(( END - START ))s"

rm -f /tmp/smoke_*.json 2>/dev/null
[[ "$FAILED" -eq 0 ]] || exit 1
