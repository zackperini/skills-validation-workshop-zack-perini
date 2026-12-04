#!/usr/bin/env bash
# Deploy step 05 (scripted option): register the deployed agent with a Gemini
# Enterprise app. The Console steps in README.md do the same; use one, not both.
#   bash deploy/05_register_in_gemini_enterprise.sh <APP_ID>          # register
#   bash deploy/05_register_in_gemini_enterprise.sh <APP_ID> --list   # list the app's agents
# APP_ID: Gemini Enterprise > Apps > "ID" column, e.g. ads-ops-app_1796400000000
source "$(dirname "$0")/../scripts/_common.sh"

APP_ID="${1:?Usage: $0 <APP_ID> [--list]}"
APP_LOCATION="${APP_LOCATION:-global}"   # global | us | eu (the app's location)
HOST="${APP_LOCATION}-discoveryengine.googleapis.com"
AGENTS_URL="https://${HOST}/v1alpha/projects/${PROJECT_ID}/locations/${APP_LOCATION}/collections/default_collection/engines/${APP_ID}/assistants/default_assistant/agents"

if [[ "${2:-}" == "--list" ]]; then
  api GET "${AGENTS_URL}"; echo; exit 0
fi

RESOURCE="$(head -n1 deploy/agent_runtime.txt 2>/dev/null || true)"
[[ -n "$RESOURCE" ]] || { echo "deploy/agent_runtime.txt is empty; run deploy/02 first." >&2; exit 1; }
log "Registering ${RESOURCE} with app ${APP_ID} (${APP_LOCATION})"
api POST "${AGENTS_URL}" "$(cat <<JSON
{
  "displayName": "ADS Operations Assistant",
  "description": "Alaska Department of Snow storm operations assistant. Use it for road status and closures, plow and crew dispatch, drafting public safety alerts, ADS policies and procedures, and live weather and avalanche conditions. Actions are only applied after the operator confirms them.",
  "adkAgentDefinition": {
    "provisionedReasoningEngine": { "reasoningEngine": "${RESOURCE}" }
  }
}
JSON
)"
echo
echo "Done. Open the app's web URL, choose Agents > ADS Operations Assistant, and try the prompts in README.md."
