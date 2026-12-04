#!/usr/bin/env bash
# Step 1: deploy the fact_checker agent to Agent Runtime (Agent Platform).
#
# Run from the challenge-5-deployment folder:
#   bash deploy/01_deploy_agent_runtime.sh
#
# Re-running updates the same Agent Runtime instance (it reuses the ID saved
# in deploy/agent_runtime.txt) instead of creating a second one.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-qwiklabs-gcp-03-7f1a41872905}"
# Agent Runtime must run in a real region. `global` is not accepted here.
# The model itself still calls the global endpoint (see fact_checker/agent.py).
REGION="${REGION:-us-central1}"
DISPLAY_NAME="${DISPLAY_NAME:-Fact Checker (Challenge 5)}"
DESCRIPTION="Checks claims and answers factual questions using Google Search."

cd "$(dirname "$0")/.."
RECORD_FILE="deploy/agent_runtime.txt"

echo "==> Project: ${PROJECT_ID}   Region: ${REGION}"
gcloud config set project "${PROJECT_ID}" >/dev/null

echo "==> Enabling required APIs (no-op if already on)"
gcloud services enable \
  aiplatform.googleapis.com \
  cloudbuild.googleapis.com \
  discoveryengine.googleapis.com \
  --project "${PROJECT_ID}"

UPDATE_ARGS=()
if [[ -s "${RECORD_FILE}" ]]; then
  EXISTING="$(head -n1 "${RECORD_FILE}")"
  echo "==> Updating existing instance: ${EXISTING}"
  UPDATE_ARGS=(--agent_engine_id "${EXISTING##*/}")
fi

echo "==> Deploying (Cloud Build runs remotely; this usually takes 5-10 minutes)"
LOG="$(mktemp)"
adk deploy agent_engine \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --display_name "${DISPLAY_NAME}" \
  --description "${DESCRIPTION}" \
  ${UPDATE_ARGS[@]+"${UPDATE_ARGS[@]}"} \
  fact_checker 2>&1 | tee "${LOG}"

RESOURCE="$(grep -oE 'projects/[^ ]+/locations/[^ ]+/reasoningEngines/[0-9]+' "${LOG}" | tail -n1 || true)"
if [[ -z "${RESOURCE}" ]]; then
  echo "!! Could not find the Agent Runtime resource name in the output above." >&2
  exit 1
fi

echo "${RESOURCE}" > "${RECORD_FILE}"
echo
echo "==> Saved resource name to ${RECORD_FILE}:"
echo "    ${RESOURCE}"
echo "    Paste this into the 'Agent Runtime resource path' field in Gemini Enterprise,"
echo "    or run: bash deploy/02_register_in_gemini_enterprise.sh <APP_ID>"
