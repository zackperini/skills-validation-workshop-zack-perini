#!/usr/bin/env bash
# One-time Google Cloud setup for Challenge 3, run from the Antigravity terminal.
# Usage: bash scripts/setup_gcp.sh <PROJECT_ID>
set -euo pipefail

PROJECT_ID="${1:-$(gcloud config get-value project 2>/dev/null)}"
if [[ -z "${PROJECT_ID}" ]]; then
  echo "Usage: bash scripts/setup_gcp.sh <PROJECT_ID>" >&2
  exit 1
fi
ACCOUNT="$(gcloud config get-value account 2>/dev/null)"
echo "Project: ${PROJECT_ID}"
echo "Account: ${ACCOUNT}"

gcloud config set project "${PROJECT_ID}"

echo "==> Enabling APIs (Vertex AI, BigQuery)"
gcloud services enable aiplatform.googleapis.com bigquery.googleapis.com \
  --project="${PROJECT_ID}"

echo "==> Enabling the BigQuery remote MCP server"
# Some projects get this automatically with the BigQuery API; harmless if so.
gcloud components install beta --quiet >/dev/null 2>&1 || true
gcloud beta services mcp enable bigquery.googleapis.com --project="${PROJECT_ID}" \
  || echo "WARN: could not enable the MCP server from gcloud. See README, 'If something fails'."

echo "==> Granting roles needed to call the BigQuery MCP server"
for ROLE in roles/mcp.toolUser roles/bigquery.jobUser roles/bigquery.dataViewer; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="user:${ACCOUNT}" --role="${ROLE}" --condition=None --quiet >/dev/null \
    && echo "   granted ${ROLE}" \
    || echo "   WARN: could not grant ${ROLE} (lab may block IAM edits; Owner/Editor may already cover it)"
done

echo "==> Setting the ADC quota project"
gcloud auth application-default set-quota-project "${PROJECT_ID}" || true

echo "Done. Next: python scripts/smoke_test.py"
