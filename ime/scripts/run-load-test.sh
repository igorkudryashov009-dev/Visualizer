#!/usr/bin/env bash
# PROMPT-26: Запуск нагрузочного теста Locust на staging. Сохраняет HTML отчёт, публикует в Slack.
set -e

SCENARIO="${1:-normal_load}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOAD_DIR="${ROOT}/tests/load"
REPORTS_DIR="${ROOT}/reports"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
HTML_REPORT="${REPORTS_DIR}/load_test_${TIMESTAMP}.html"
CSV_PREFIX="${REPORTS_DIR}/load_${TIMESTAMP}_"
HOST="${LOCUST_HOST:-http://localhost:8000}"

mkdir -p "$REPORTS_DIR"

# Параметры сценария из scenarios.py (синхрон с Python)
case "$SCENARIO" in
  light_load)   USERS=10;  RATE="0.33"; DURATION="300" ;;
  normal_load)  USERS=100; RATE="1.67"; DURATION="600" ;;
  peak_load)    USERS=500; RATE="4.17"; DURATION="900" ;;
  stress_test)  USERS=1000; RATE="33";  DURATION="3600" ;;
  spike_test)   USERS=500; RATE="16.67"; DURATION="60" ;;
  *) echo "Unknown scenario: $SCENARIO. Use: light_load|normal_load|peak_load|stress_test|spike_test"; exit 2 ;;
esac

echo "Running Locust: scenario=$SCENARIO, host=$HOST, users=$USERS, duration=${DURATION}s"
cd "$ROOT"
locust \
  -f "${LOAD_DIR}/locustfile.py" \
  --host="$HOST" \
  --headless \
  --users "$USERS" \
  --spawn-rate "$RATE" \
  --run-time "${DURATION}s" \
  --html "$HTML_REPORT" \
  --csv "${CSV_PREFIX}"

echo "Report saved: $HTML_REPORT"

# SLA проверка (блокирует CI при нарушении)
SLA_EXIT=0
PYTHON="${PYTHON:-python}"
if [ -f "${CSV_PREFIX}stats.csv" ]; then
  "$PYTHON" "${LOAD_DIR}/acceptance_criteria.py" \
    --csv "${CSV_PREFIX}stats.csv" \
    --html "$HTML_REPORT" \
    --scenario "$SCENARIO" || SLA_EXIT=$?
fi

# Slack: публикация ссылки на отчёт (если заданы переменные)
if [ -n "${SLACK_WEBHOOK_URL:-}" ]; then
  REPORT_LINK="${LOAD_REPORT_BASE_URL:-file://$HTML_REPORT}"
  PAYLOAD="{\"text\": \"Load test finished: scenario=$SCENARIO, report: $REPORT_LINK\"}"
  curl -s -X POST -H "Content-type: application/json" --data "$PAYLOAD" "$SLACK_WEBHOOK_URL" || true
fi

exit "${SLA_EXIT:-0}"
