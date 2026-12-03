#!/usr/bin/env bash
# Builds the Cairnfield RAG data store in Vertex AI Search (AI Applications):
#   1. enables APIs  2. uploads docs to GCS  3. writes a metadata JSONL manifest
#   4. creates an unstructured data store  5. imports docs with metadata  6. waits, then smoke-tests search
# Idempotent: safe to re-run (existing bucket/data store are reused; import reconciles).
# Usage: bash scripts/create_datastore.sh
source "$(dirname "$0")/_common.sh"

echo "== Project ${PROJECT_ID} | bucket gs://${BUCKET} | data store ${DS_ID} (${DS_LOCATION})"

echo "-- 1/6 Enabling APIs"
gcloud services enable discoveryengine.googleapis.com storage.googleapis.com aiplatform.googleapis.com \
  --project "${PROJECT_ID}"

echo "-- 2/6 Uploading documents"
if ! gcloud storage buckets describe "gs://${BUCKET}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${BUCKET}" --project "${PROJECT_ID}" --location=US --uniform-bucket-level-access
fi
gcloud storage cp "${DOCS_DIR}"/*.txt "gs://${BUCKET}/docs/"

echo "-- 3/6 Writing metadata manifest (structData: title, doc_type, doc_id)"
MANIFEST="$(mktemp)"
for f in "${DOCS_DIR}"/*.txt; do
  base="$(basename "$f")"
  title="$(head -1 "$f" | sed 's/"/\\"/g')"
  doc_id="$(grep -o 'Document ID: [A-Z0-9-]*' "$f" | head -1 | awk '{print $3}')"
  case "${doc_id}" in
    CF-POL-*)  doc_type="policy" ;;
    CF-SPEC-*) doc_type="product_spec" ;;
    CF-OPS-*)  doc_type="operations" ;;
    *)         doc_type="other" ;;
  esac
  id="$(echo "${doc_id:-${base%.txt}}" | tr 'A-Z' 'a-z')"
  printf '{"id":"%s","structData":{"title":"%s","doc_type":"%s","doc_id":"%s"},"content":{"mimeType":"text/plain","uri":"gs://%s/docs/%s"}}\n' \
    "${id}" "${title}" "${doc_type}" "${doc_id}" "${BUCKET}" "${base}" >> "${MANIFEST}"
done
gcloud storage cp "${MANIFEST}" "gs://${BUCKET}/manifest/cairnfield-docs.jsonl"
rm -f "${MANIFEST}"

echo "-- 4/6 Creating data store (if missing)"
EXISTING="$(api GET "${DE_HOST}/v1/${DS_NAME}")"
# (the API returns names with the project NUMBER, so match on the data store ID suffix)
if grep -q "dataStores/${DS_ID}\"" <<<"${EXISTING}"; then
  echo "   exists: ${DS_NAME}"
else
  CREATE="$(api POST "${DE_HOST}/v1/${DS_PARENT}/dataStores?dataStoreId=${DS_ID}" \
    "{\"displayName\":\"Cairnfield Outfitters Docs\",\"industryVertical\":\"GENERIC\",\"solutionTypes\":[\"SOLUTION_TYPE_SEARCH\"],\"contentConfig\":\"CONTENT_REQUIRED\"}")"
  echo "${CREATE}" | head -c 600; echo
  if grep -q '"error"' <<<"${CREATE}"; then echo "ERROR creating data store" >&2; exit 1; fi
  echo "   waiting 20s for the data store to be ready..."; sleep 20
fi

echo "-- 5/6 Importing documents with metadata"
IMPORT="$(api POST "${DE_HOST}/v1/${DS_NAME}/branches/default_branch/documents:import" \
  "{\"gcsSource\":{\"inputUris\":[\"gs://${BUCKET}/manifest/cairnfield-docs.jsonl\"],\"dataSchema\":\"document\"},\"reconciliationMode\":\"FULL\"}")"
OP="$(grep -o '"name": "[^"]*operations/[^"]*"' <<<"${IMPORT}" | head -1 | cut -d'"' -f4)"
if [[ -z "${OP}" ]]; then echo "ERROR starting import: ${IMPORT}" >&2; exit 1; fi
echo "   operation: ${OP}"

echo "-- 6/6 Waiting for import (usually 2–10 min)"
for i in $(seq 1 60); do
  STATUS="$(api GET "${DE_HOST}/v1/${OP}")"
  if grep -q '"done": true' <<<"${STATUS}"; then
    echo "${STATUS}" | grep -E 'successCount|failureCount|"error"' || true
    break
  fi
  sleep 15; echo "   ...still importing ($((i*15))s)"
done

echo "-- Smoke test search (indexing can lag the import by a few minutes)"
api POST "${DE_HOST}/v1/${DS_NAME}/servingConfigs/default_search:search" \
  '{"query":"How many days do I have to return unused gear?","pageSize":3}' \
  | grep -oE '"(id|title)": "[^"]*"' | head -6 || true

echo
echo "Done. Data store full name (the agent builds this from .env):"
echo "  ${DS_NAME}"
