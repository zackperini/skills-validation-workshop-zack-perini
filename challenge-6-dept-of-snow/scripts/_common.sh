#!/usr/bin/env bash
# Shared setup for every script in scripts/ and deploy/. Sourced, not run.
#   * cds to the challenge folder
#   * activates .venv if present
#   * exports everything in .env so gcloud, adk, pytest and our tools agree
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="${REPO_ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
cd "$REPO_ROOT"

if [[ -z "${VIRTUAL_ENV:-}" && -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
PY="${PYTHON:-python}"
command -v "$PY" >/dev/null 2>&1 || PY=python3

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
else
  echo "WARN: .env not found. Run: cp .env.example .env  (then check the project id)" >&2
fi

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
if [[ -z "${PROJECT_ID}" ]]; then
  echo "ERROR: no project. Set GOOGLE_CLOUD_PROJECT in .env." >&2
  exit 1
fi
export GOOGLE_CLOUD_PROJECT="${PROJECT_ID}"

# RAG data store (Vertex AI Search / AI Applications)
DS_ID="${ADS_DATASTORE_ID:-ads-policy-docs}"
DS_LOCATION="${ADS_DATASTORE_LOCATION:-global}"
BUCKET="${ADS_BUCKET:-${PROJECT_ID}-ads-policy-docs}"
DOCS_DIR="${REPO_ROOT}/data/ads-docs"
if [[ "${DS_LOCATION}" == "global" ]]; then
  DE_HOST="https://discoveryengine.googleapis.com"
else
  DE_HOST="https://${DS_LOCATION}-discoveryengine.googleapis.com"
fi
DS_PARENT="projects/${PROJECT_ID}/locations/${DS_LOCATION}/collections/default_collection"
DS_NAME="${DS_PARENT}/dataStores/${DS_ID}"

# Evaluation
EVAL_BATCH_SIZE="${EVAL_BATCH_SIZE:-4}"
EVAL_PARALLELISM="${EVAL_PARALLELISM:-1}"
EVAL_MAX_PASSES="${EVAL_MAX_PASSES:-3}"
EVAL_COOLDOWN_SECONDS="${EVAL_COOLDOWN_SECONDS:-60}"

STATE_DIR="${REPO_ROOT}/.state"
mkdir -p "${STATE_DIR}"

log() { printf '\n==> %s\n' "$*"; }
stamp() { date -u +%Y%m%dT%H%M%SZ; }
token() { gcloud auth print-access-token; }

# Authenticated JSON call billed to the lab project (Challenge 2 helper).
api() {
  local method="$1" url="$2" body="${3:-}"
  if [[ -n "${body}" ]]; then
    curl -sS -X "${method}" "${url}" \
      -H "Authorization: Bearer $(token)" -H "X-Goog-User-Project: ${PROJECT_ID}" \
      -H "Content-Type: application/json" --data "${body}"
  else
    curl -sS -X "${method}" "${url}" \
      -H "Authorization: Bearer $(token)" -H "X-Goog-User-Project: ${PROJECT_ID}"
  fi
}
