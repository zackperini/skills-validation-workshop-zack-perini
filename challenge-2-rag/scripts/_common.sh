#!/usr/bin/env bash
# Shared config loader for the setup scripts. Reads cairnfield_concierge/.env.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${REPO_ROOT}/cairnfield_concierge/.env"

if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
else
  echo "WARN: ${ENV_FILE} not found. Copy cairnfield_concierge/.env.example to .env first." >&2
fi

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
MODEL="${CAIRNFIELD_MODEL:-gemini-2.5-flash}"
DS_ID="${CAIRNFIELD_DATASTORE_ID:-cairnfield-docs}"
DS_LOCATION="${CAIRNFIELD_DATASTORE_LOCATION:-global}"
BUCKET="${CAIRNFIELD_BUCKET:-${PROJECT_ID}-cairnfield-docs}"
DOCS_DIR="${REPO_ROOT}/data/cairnfield-docs"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: no project. Set GOOGLE_CLOUD_PROJECT in .env or run: gcloud config set project <id>" >&2
  exit 1
fi

if [[ "${DS_LOCATION}" == "global" ]]; then
  DE_HOST="https://discoveryengine.googleapis.com"
else
  DE_HOST="https://${DS_LOCATION}-discoveryengine.googleapis.com"
fi
DS_PARENT="projects/${PROJECT_ID}/locations/${DS_LOCATION}/collections/default_collection"
DS_NAME="${DS_PARENT}/dataStores/${DS_ID}"

token() { gcloud auth print-access-token; }

# curl wrapper: authenticated JSON call billed to the lab project
api() {
  local method="$1" url="$2" body="${3:-}"
  if [[ -n "${body}" ]]; then
    curl -sS -X "${method}" "${url}" \
      -H "Authorization: Bearer $(token)" \
      -H "X-Goog-User-Project: ${PROJECT_ID}" \
      -H "Content-Type: application/json" \
      --data "${body}"
  else
    curl -sS -X "${method}" "${url}" \
      -H "Authorization: Bearer $(token)" \
      -H "X-Goog-User-Project: ${PROJECT_ID}"
  fi
}
