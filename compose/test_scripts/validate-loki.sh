#!/usr/bin/env bash
# Send one test log to Loki, then query it back to confirm it was stored.
set -euo pipefail

LOKI_URL="${LOKI_URL:-http://localhost:3100}"
JOB="loki-validation"
MSG="hello-from-loki-validation-$(date +%s)"
# Loki wants timestamps as Unix nanoseconds (seconds + 9 zeros). Works on macOS.
TS="$(date +%s)000000000"

echo "1) Sending a test log to Loki at ${LOKI_URL} ..."
PUSH_CODE=$(curl -sS -o /tmp/loki-push.out -w "%{http_code}" \
  -X POST "${LOKI_URL}/loki/api/v1/push" \
  -H "Content-Type: application/json" \
  -d "{\"streams\":[{\"stream\":{\"job\":\"${JOB}\"},\"values\":[[\"${TS}\",\"${MSG}\"]]}]}")

if [[ "${PUSH_CODE}" != "204" ]]; then
  echo "FAILED: Loki did not accept the log (HTTP ${PUSH_CODE})."
  cat /tmp/loki-push.out
  exit 1
fi
echo "   Loki accepted the log."

echo "2) Waiting 2 seconds, then querying Loki for that log ..."
sleep 2

START_NS="$(( $(date +%s) - 120 ))000000000"
END_NS="$(( $(date +%s) + 60 ))000000000"

RESULT=$(curl -sS -G "${LOKI_URL}/loki/api/v1/query_range" \
  --data-urlencode "query={job=\"${JOB}\"}" \
  --data-urlencode "start=${START_NS}" \
  --data-urlencode "end=${END_NS}" \
  --data-urlencode "limit=20")

echo "3) Checking that the same log line came back ..."
if echo "${RESULT}" | grep -q "${MSG}"; then
  echo "SUCCESS: Loki received, stored, and returned the log."
  echo "   ${MSG}"
else
  echo "FAILED: the log was not found in Loki."
  echo "${RESULT}"
  exit 1
fi
