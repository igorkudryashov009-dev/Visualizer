#!/usr/bin/env bash
# PROMPT-27: Rollback к указанной VERSION или к предыдущему ревизу.
set -euo pipefail

VERSION="${1:-}"
ENVIRONMENT="${2:-}"

if [[ $# -eq 1 ]]; then
  ENVIRONMENT="$1"
  VERSION=""
elif [[ $# -eq 2 ]]; then
  VERSION="$1"
  ENVIRONMENT="$2"
else
  echo "Usage: $0 [VERSION] ENVIRONMENT"
  echo "  VERSION     - тег образа для отката (если не указан — откат к предыдущей ревизии)"
  echo "  ENVIRONMENT - staging или production"
  exit 2
fi

if [[ "$ENVIRONMENT" != "staging" ]] && [[ "$ENVIRONMENT" != "production" ]]; then
  echo "ENVIRONMENT must be staging or production"
  exit 2
fi

NAMESPACE_STAGING="${NAMESPACE_STAGING:-ime-staging}"
NAMESPACE_PROD="${NAMESPACE_PROD:-ime-production}"
IMAGE="${IMAGE:-ghcr.io/org/ime-api}"
SLACK_WEBHOOK_URL="${SLACK_WEBHOOK_URL:-}"
DEPLOYMENTS=(api worker-generation worker-processing worker-analytics)

case "$ENVIRONMENT" in
  staging)  NAMESPACE="$NAMESPACE_STAGING" ;;
  production) NAMESPACE="$NAMESPACE_PROD" ;;
esac

send_slack() {
  local msg="$1"
  if [[ -n "${SLACK_WEBHOOK_URL}" ]]; then
    curl -sS -X POST "${SLACK_WEBHOOK_URL}" \
      -H 'Content-Type: application/json' \
      -d "{\"text\": \"[rollback] IME: ${msg}\"}" || true
  fi
}

log() { echo "[$(date -Iseconds)] $*"; }

log "Rollback target: ${ENVIRONMENT} (namespace ${NAMESPACE})"

if [[ -z "$VERSION" ]]; then
  log "Rolling back to previous revision (rollout undo)..."
  for dep in "${DEPLOYMENTS[@]}"; do
    if kubectl get deployment -n "${NAMESPACE}" "${dep}" &>/dev/null; then
      kubectl rollout undo "deployment/${dep}" -n "${NAMESPACE}"
      log "Undid deployment/${dep}"
    fi
  done
  kubectl rollout status "deployment/api" -n "${NAMESPACE}" --timeout=300s
  send_slack "Rollback to previous revision completed for ${ENVIRONMENT}"
else
  FULL_IMAGE="${IMAGE}:${VERSION}"
  log "Rolling back to image ${FULL_IMAGE}..."
  for dep in "${DEPLOYMENTS[@]}"; do
    if kubectl get deployment -n "${NAMESPACE}" "${dep}" &>/dev/null; then
      kubectl set image "deployment/${dep}" -n "${NAMESPACE}" "*=${FULL_IMAGE}" --record
      log "Set deployment/${dep} to ${FULL_IMAGE}"
    fi
  done
  log "Waiting for rollout..."
  for dep in "${DEPLOYMENTS[@]}"; do
    if kubectl get deployment -n "${NAMESPACE}" "${dep}" &>/dev/null; then
      kubectl rollout status "deployment/${dep}" -n "${NAMESPACE}" --timeout=300s
    fi
  done
  send_slack "Rollback to ${VERSION} completed for ${ENVIRONMENT}"
fi

log "Done."
