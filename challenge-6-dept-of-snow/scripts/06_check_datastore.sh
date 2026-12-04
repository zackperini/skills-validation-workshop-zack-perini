#!/usr/bin/env bash
# Step 06: wait for the import (if one is recorded), then run a test search.
#   bash scripts/06_check_datastore.sh            # wait up to 15 min, then search
#   bash scripts/06_check_datastore.sh --no-wait  # just search
source "$(dirname "$0")/_common.sh"

OP_FILE="${STATE_DIR}/import_operation.txt"
if [[ "${1:-}" != "--no-wait" && -s "${OP_FILE}" ]]; then
  OP="$(cat "${OP_FILE}")"
  log "Waiting for ${OP}"
  for i in $(seq 1 60); do
    STATUS="$(api GET "${DE_HOST}/v1/${OP}")"
    if grep -q '"done": true' <<<"${STATUS}"; then
      echo "${STATUS}" | grep -E 'successCount|failureCount|"error"' || true
      break
    fi
    sleep 15; echo "   ...still importing ($((i*15))s)"
  done
fi

log "Test search (indexing can lag the import by a few minutes; re-run if empty)"
api POST "${DE_HOST}/v1/${DS_NAME}/servingConfigs/default_search:search" \
  '{"query":"How many hours on shift before an operator cannot take a new assignment?","pageSize":3}' \
  | grep -oE '"(id|title)": "[^"]*"' | head -6 || true
echo
echo "Data store for the agent: ${DS_NAME}"
