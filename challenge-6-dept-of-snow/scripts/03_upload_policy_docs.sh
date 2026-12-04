#!/usr/bin/env bash
# Step 03: upload the ADS policy documents and a metadata manifest to Cloud Storage.
# Idempotent: reuses the bucket and overwrites the objects.
source "$(dirname "$0")/_common.sh"

log "Bucket gs://${BUCKET}"
if ! gcloud storage buckets describe "gs://${BUCKET}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${BUCKET}" --project "${PROJECT_ID}" --location=US --uniform-bucket-level-access
fi
gcloud storage cp "${DOCS_DIR}"/*.txt "gs://${BUCKET}/docs/"

log "Writing metadata manifest (structData: title, doc_type, doc_id)"
MANIFEST="${STATE_DIR}/ads-docs-manifest.jsonl"
: > "${MANIFEST}"
for f in "${DOCS_DIR}"/*.txt; do
  base="$(basename "$f")"
  title="$(head -1 "$f" | sed 's/"/\\"/g')"
  doc_id="$(grep -o 'Document ID: [A-Z0-9-]*' "$f" | head -1 | awk '{print $3}')"
  case "${doc_id}" in
    ADS-POL-*) doc_type="policy" ;;
    ADS-SOP-*) doc_type="procedure" ;;
    *)         doc_type="other" ;;
  esac
  id="$(echo "${doc_id:-${base%.txt}}" | tr 'A-Z' 'a-z')"
  printf '{"id":"%s","structData":{"title":"%s","doc_type":"%s","doc_id":"%s"},"content":{"mimeType":"text/plain","uri":"gs://%s/docs/%s"}}\n' \
    "${id}" "${title}" "${doc_type}" "${doc_id}" "${BUCKET}" "${base}" >> "${MANIFEST}"
done
gcloud storage cp "${MANIFEST}" "gs://${BUCKET}/manifest/ads-docs.jsonl"
echo "Uploaded $(ls "${DOCS_DIR}"/*.txt | wc -l | tr -d ' ') documents and the manifest."
