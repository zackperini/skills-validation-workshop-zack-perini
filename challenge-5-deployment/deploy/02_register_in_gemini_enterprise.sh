#!/usr/bin/env bash
# Step 2 (scripted option): register the deployed agent with a Gemini
# Enterprise app. The Console steps in README.md do the same thing; use
# whichever is easier. Do not run both, or the agent is listed twice.
#
# Usage (from the challenge-5-deployment folder):
#   bash deploy/02_register_in_gemini_enterprise.sh <APP_ID>          # register
#   bash deploy/02_register_in_gemini_enterprise.sh <APP_ID> --list   # list agents in the app
#
# APP_ID is shown in Gemini Enterprise > Apps (the "ID" column), e.g.
# fact-checker-app_1764800000000.
set -euo pipefail

APP_ID="${1:?Usage: $0 <APP_ID> [--list]}"
PROJECT_ID="${PROJECT_ID:-qwiklabs-gcp-03-7f1a41872905}"
APP_LOCATION="${APP_LOCATION:-global}"   # global | us | eu (the app's location)

cd "$(dirname "$0")/.."
RECORD_FILE="deploy/agent_runtime.txt"

HOST="${APP_LOCATION}-discoveryengine.googleapis.com"
AGENTS_URL="https://${HOST}/v1alpha/projects/${PROJECT_ID}/locations/${APP_LOCATION}/collections/default_collection/engines/${APP_ID}/assistants/default_assistant/agents"
TOKEN="$(gcloud auth print-access-token)"

if [[ "${2:-}" == "--list" ]]; then
  curl -sS -H "Authorization: Bearer ${TOKEN}" \
       -H "X-Goog-User-Project: ${PROJECT_ID}" \
       "${AGENTS_URL}"
  echo
  exit 0
fi

RESOURCE="$(head -n1 "${RECORD_FILE}" 2>/dev/null || true)"
if [[ -z "${RESOURCE}" ]]; then
  echo "!! ${RECORD_FILE} is empty. Run deploy/01_deploy_agent_runtime.sh first." >&2
  exit 1
fi

echo "==> Registering ${RESOURCE}"
echo "    with app ${APP_ID} (${APP_LOCATION})"
curl -sS -X POST \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -H "X-Goog-User-Project: ${PROJECT_ID}" \
  "${AGENTS_URL}" \
  -d @- <<JSON
{
  "displayName": "Fact Checker",
  "description": "Checks whether a statement is true and answers factual questions using Google Search, citing sources. Use it for fact-checking claims, verifying numbers or dates, and current-events questions.",
  "adkAgentDefinition": {
    "provisionedReasoningEngine": {
      "reasoningEngine": "${RESOURCE}"
    }
  }
}
JSON
echo
echo "==> Done. Open the app's web URL, pick 'Fact Checker' under Agents, and ask a question."
