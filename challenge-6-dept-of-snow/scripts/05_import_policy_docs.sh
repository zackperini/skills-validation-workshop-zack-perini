#!/usr/bin/env bash
# Step 05: start importing the documents into the data store (returns immediately).
# The operation name is saved to .state/import_operation.txt for step 06.
source "$(dirname "$0")/_common.sh"

log "Importing gs://${BUCKET}/manifest/ads-docs.jsonl into ${DS_ID}"
IMPORT="$(api POST "${DE_HOST}/v1/${DS_NAME}/branches/default_branch/documents:import" \
  "{\"gcsSource\":{\"inputUris\":[\"gs://${BUCKET}/manifest/ads-docs.jsonl\"],\"dataSchema\":\"document\"},\"reconciliationMode\":\"FULL\"}")"
OP="$(grep -o '"name": "[^"]*operations/[^"]*"' <<<"${IMPORT}" | head -1 | cut -d'"' -f4)"
if [[ -z "${OP}" ]]; then echo "ERROR starting import: ${IMPORT}" >&2; exit 1; fi
echo "${OP}" > "${STATE_DIR}/import_operation.txt"
echo "Started: ${OP}"
echo "Next: bash scripts/06_check_datastore.sh  (import usually takes 2-10 minutes)"
