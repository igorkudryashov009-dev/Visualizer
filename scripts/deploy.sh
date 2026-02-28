#!/usr/bin/env bash
# PROMPT-27: Production deploy с pre/post проверками, backup в MinIO, trap rollback и Slack.
set -euo pipefail

VERSION="${1:-}"
ENVIRONMENT="${2:-}"

if [[ -z "$VERSION" ]] || [[ -z "$ENVIRONMENT" ]]; then
  echo "Usage: $0 VERSION ENVIRONMENT"
  echo "  VERSION     - тег образа (например v1.2.3 или sha-abc1234)"
  echo "  ENVIRONMENT - staging или production"
  exit 2
fi

if [[ "$ENVIRONMENT" != "staging" ]] && [[ "$ENVIRONMENT" != "production" ]]; then
  echo "ENVIRONMENT must be staging or production"
  exit 2
fi

# Конфигурация
NAMESPACE_STAGING="${NAMESPACE_STAGING:-ime-staging}"
NAMESPACE_PROD="${NAMESPACE_PROD:-ime-production}"
IMAGE="${IMAGE:-ghcr.io/org/ime-api}"
FULL_IMAGE="${IMAGE}:${VERSION}"
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}"
API_URL_STAGING="${API_URL_STAGING:-https://api-staging.ime.example.com}"
API_URL_PROD="${API_URL_PROD:-https://api.ime.example.com}"
DEPLOY_TIMEOUT="${DEPLOY_TIMEOUT:-300}"
K8S_CONTEXT_FILE="${K8S_CONTEXT_FILE:-.k8s-context}"
POSTGRES_POD_LABEL="${POSTGRES_POD_LABEL:-app=postgres}"
POSTGRES_NAMESPACE="${POSTGRES_NAMESPACE:-ime-data}"
MINIO_ALIAS="${MINIO_ALIAS:-ime-backup}"
MINIO_BUCKET="${MINIO_BUCKET:-ime-pg-backups}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://prometheus.monitoring.svc:9090}"
DEPLOY_LINK="${DEPLOY_LINK:-https://github.com/org/repo/actions}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEPLOYMENTS=(api worker-generation worker-processing worker-analytics)
BACKUP_OBJECT_NAME=""
DEPLOYED_NAMESPACE=""

case "$ENVIRONMENT" in
  staging)  DEPLOYED_NAMESPACE="$NAMESPACE_STAGING"; API_URL="$API_URL_STAGING" ;;
  production) DEPLOYED_NAMESPACE="$NAMESPACE_PROD";  API_URL="$API_URL_PROD" ;;
esac

send_slack() {
  local msg="$1"
  local level="${2:-warning}"
  if [[ -n "${SLACK_WEBHOOK_URL}" ]]; then
    curl -sS -X POST "${SLACK_WEBHOOK_URL}" \
      -H 'Content-Type: application/json' \
      -d "{\"text\": \"[${level}] IME Deploy: ${msg}\"}" || true
  fi
}

log() { echo "[$(date -Iseconds)] $*"; }

do_rollback() {
  log "Executing rollback for namespace ${DEPLOYED_NAMESPACE}..."
  for dep in "${DEPLOYMENTS[@]}"; do
  if kubectl get deployment -n "${DEPLOYED_NAMESPACE}" "${dep}" &>/dev/null; then
      kubectl rollout undo "deployment/${dep}" -n "${DEPLOYED_NAMESPACE}" 2>/dev/null || true
  fi
  done
  send_slack "Deploy FAILED — rolled back to previous version (env=${ENVIRONMENT}, image=${FULL_IMAGE})" "critical"
}

cleanup_and_exit() {
  local code="${1:-1}"
  do_rollback
  exit "$code"
}

trap 'cleanup_and_exit 1' ERR

# --- Pre-deploy: контекст kubectl ---
log "Checking kubectl context..."
if [[ ! -f "${ROOT}/${K8S_CONTEXT_FILE}" ]]; then
  log "WARN: ${K8S_CONTEXT_FILE} not found, skipping context check"
else
  EXPECTED_CTX="$(grep -v '^#' "${ROOT}/${K8S_CONTEXT_FILE}" | grep -v '^[[:space:]]*$' | head -1)"
  CURRENT_CTX="$(kubectl config current-context 2>/dev/null)" || { send_slack "kubectl context not set"; exit 1; }
  if [[ "$CURRENT_CTX" != "$EXPECTED_CTX" ]]; then
    log "Current context '$CURRENT_CTX' does not match expected '$EXPECTED_CTX' in ${K8S_CONTEXT_FILE}"
    send_slack "Wrong kubectl context: $CURRENT_CTX (expected $EXPECTED_CTX)"
    exit 1
  fi
  log "Context OK: $CURRENT_CTX"
fi

# --- Pre-deploy: образ в GHCR ---
log "Checking image ${FULL_IMAGE} in registry..."
if command -v crane &>/dev/null; then
  crane manifest "${FULL_IMAGE}" >/dev/null 2>&1 || { send_slack "Image ${FULL_IMAGE} not found in registry"; exit 1; }
elif command -v docker &>/dev/null; then
  docker manifest inspect "${FULL_IMAGE}" >/dev/null 2>&1 || { send_slack "Image ${FULL_IMAGE} not found"; exit 1; }
else
  log "WARN: crane/docker not found, skipping image check"
fi
log "Image OK"

# --- Pre-deploy: smoke на staging при деплое в production ---
if [[ "$ENVIRONMENT" == "production" ]]; then
  log "Running smoke tests on staging (${API_URL_STAGING})..."
  if ! "${SCRIPT_DIR}/smoke-tests.sh" staging; then
    send_slack "Staging smoke tests failed — aborting production deploy"
    exit 1
  fi
fi

# --- Backup: pg_dump через kubectl exec, загрузка в MinIO ---
BACKUP_TS="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILENAME="ime_pre_deploy_${ENVIRONMENT}_${BACKUP_TS}.sql.gz"
BACKUP_OBJECT_NAME="${BACKUP_FILENAME}"
if kubectl get pods -n "${POSTGRES_NAMESPACE}" -l "${POSTGRES_POD_LABEL}" --no-headers 2>/dev/null | head -1 | grep -q Running; then
  PG_POD="$(kubectl get pods -n "${POSTGRES_NAMESPACE}" -l "${POSTGRES_POD_LABEL}" -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)"
  if [[ -n "$PG_POD" ]]; then
    log "Backing up DB via pod ${POSTGRES_NAMESPACE}/${PG_POD}..."
    TMP_DUMP="$(mktemp)"
    if kubectl exec -n "${POSTGRES_NAMESPACE}" "${PG_POD}" -- pg_dump -U postgres -Fc -f /tmp/backup.dump 2>/dev/null; then
      kubectl cp "${POSTGRES_NAMESPACE}/${PG_POD}:/tmp/backup.dump" "${TMP_DUMP}" 2>/dev/null || true
      if [[ -f "$TMP_DUMP" ]] && command -v mc &>/dev/null; then
        gzip -c "${TMP_DUMP}" > "${TMP_DUMP}.gz"
        mc cp "${TMP_DUMP}.gz" "${MINIO_ALIAS}/${MINIO_BUCKET}/${BACKUP_FILENAME}" 2>/dev/null && log "Backup saved to MinIO: ${MINIO_BUCKET}/${BACKUP_OBJECT_NAME}" || log "WARN: MinIO upload failed"
      fi
    else
      log "WARN: pg_dump in pod failed, continuing without backup"
    fi
    rm -f "${TMP_DUMP}" "${TMP_DUMP}.gz" 2>/dev/null
  fi
else
  log "WARN: No postgres pod found (namespace=${POSTGRES_NAMESPACE}, label=${POSTGRES_POD_LABEL}), skipping backup"
fi

# --- Деплой ---
log "Deploying ${FULL_IMAGE} to ${ENVIRONMENT} (namespace ${DEPLOYED_NAMESPACE})..."
for dep in "${DEPLOYMENTS[@]}"; do
  if kubectl get deployment -n "${DEPLOYED_NAMESPACE}" "${dep}" &>/dev/null; then
    kubectl set image "deployment/${dep}" -n "${DEPLOYED_NAMESPACE}" "*=${FULL_IMAGE}" --record
  fi
done

log "Waiting for rollout (timeout ${DEPLOY_TIMEOUT}s)..."
for dep in "${DEPLOYMENTS[@]}"; do
  if kubectl get deployment -n "${DEPLOYED_NAMESPACE}" "${dep}" &>/dev/null; then
    if ! kubectl rollout status "deployment/${dep}" -n "${DEPLOYED_NAMESPACE}" --timeout="${DEPLOY_TIMEOUT}s"; then
      log "Rollout failed for ${dep}"
      cleanup_and_exit 1
    fi
  fi
done

# --- Post-deploy: smoke тесты ---
log "Running smoke tests on ${ENVIRONMENT} (${API_URL})..."
if ! "${SCRIPT_DIR}/smoke-tests.sh" "${ENVIRONMENT}"; then
  log "Smoke tests failed after deploy"
  cleanup_and_exit 1
fi

# --- Post-deploy: пауза и проверка error rate в Prometheus ---
sleep 30
if [[ -n "${PROMETHEUS_URL}" ]] && command -v curl &>/dev/null; then
  # Запрос: 100 * (rate 5xx) / (rate all) за 5m
  QUERY='100*sum(rate(http_requests_total{status=~"5.."}[5m]))/sum(rate(http_requests_total[5m]))'
  ENCODED="$(printf '%s' "$QUERY" | jq -sRr @uri 2>/dev/null || true)"
  if [[ -n "$ENCODED" ]]; then
    ERR_RATE="$(curl -sS --connect-timeout 5 "${PROMETHEUS_URL}/api/v1/query?query=${ENCODED}" | jq -r '.data.result[0].value[1] // empty' 2>/dev/null)"
    if [[ -n "$ERR_RATE" ]] && [[ "${ERR_RATE%%.*}" -gt 5 ]]; then
      log "Prometheus error rate ${ERR_RATE}% > 5% — rolling back"
      cleanup_and_exit 1
    fi
    log "Prometheus error rate OK: ${ERR_RATE:-n/a}%"
  fi
else
  log "Skipping Prometheus check (PROMETHEUS_URL not set or curl/jq missing)"
fi

# Успех — снять trap, не делать rollback при выходе
trap - ERR

DEPLOYER="$(git config user.name 2>/dev/null || echo "unknown")"
send_slack "Deploy SUCCESS: ${VERSION} to ${ENVIRONMENT} | Deployer: ${DEPLOYER} | Report: ${DEPLOY_LINK} | Backup: ${BACKUP_OBJECT_NAME}" "good"
log "Done. Backup object for restore: ${BACKUP_OBJECT_NAME}"
