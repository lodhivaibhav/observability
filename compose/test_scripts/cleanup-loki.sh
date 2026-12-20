#!/usr/bin/env bash
# Ask Loki to delete the test logs written by validate-loki.sh.
set -euo pipefail

LOKI_URL="${LOKI_URL:-http://localhost:3100}"
JOB="loki-validation"
# Delete API uses Unix seconds (not nanoseconds).
START=$(( $(date +%s) - 86400 ))
END=$(date +%s)

echo "Requesting deletion of logs with job=${JOB} from the last 24 hours ..."
DELETE_CODE=$(curl -sS -o /tmp/loki-delete.out -w "%{http_code}" -G -X POST \
  "${LOKI_URL}/loki/api/v1/delete" \
  --data-urlencode "query={job=\"${JOB}\"}" \
  --data-urlencode "start=${START}" \
  --data-urlencode "end=${END}")

if [[ "${DELETE_CODE}" != "204" ]]; then
  echo "FAILED: Loki did not accept the delete request (HTTP ${DELETE_CODE})."
  cat /tmp/loki-delete.out
  echo
  echo "If you see 404, log deletion is not enabled in this Loki setup."
  exit 1
fi

echo "SUCCESS: delete request accepted."
echo "Loki processes deletes in the background, so the test logs may still show up for a few minutes."
