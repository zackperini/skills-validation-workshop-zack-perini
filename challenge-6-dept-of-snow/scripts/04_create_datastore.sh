#!/usr/bin/env bash
# Step 04: create the Vertex AI Search (AI Applications) data store, if missing.
source "$(dirname "$0")/_common.sh"

log "Data store ${DS_ID} (${DS_LOCATION})"
EXISTING="$(api GET "${DE_HOST}/v1/${DS_NAME}")"
# The API answers with the project NUMBER in names, so match the data store id suffix.
if grep -q "dataStores/${DS_ID}\"" <<<"${EXISTING}"; then
  echo "Already exists: ${DS_NAME}"
  exit 0
fi
CREATE="$(api POST "${DE_HOST}/v1/${DS_PARENT}/dataStores?dataStoreId=${DS_ID}" \
  "{\"displayName\":\"ADS Policy and Procedure Docs\",\"industryVertical\":\"GENERIC\",\"solutionTypes\":[\"SOLUTION_TYPE_SEARCH\"],\"contentConfig\":\"CONTENT_REQUIRED\"}")"
echo "${CREATE}" | head -c 600; echo
if grep -q '"error"' <<<"${CREATE}"; then echo "ERROR creating data store" >&2; exit 1; fi
echo "Created. Give it ~20 seconds before step 05."
