#!/usr/bin/env bash
# Deploy step 04: send test questions to the deployed agent (before Gemini Enterprise).
#   bash deploy/04_test_agent_runtime.sh
#   bash deploy/04_test_agent_runtime.sh "Which roads are closed in Kenai?"
source "$(dirname "$0")/../scripts/_common.sh"
RESOURCE="$(head -n1 deploy/agent_runtime.txt 2>/dev/null || true)"
[[ -n "$RESOURCE" ]] || { echo "deploy/agent_runtime.txt is empty; run deploy/02 first." >&2; exit 1; }
"$PY" -m tools.query_deployed "$RESOURCE" "$@"
REGION="$(cut -d/ -f4 <<<"$RESOURCE")"; ID="${RESOURCE##*/}"
echo
echo "Console playground: https://console.cloud.google.com/vertex-ai/agents/locations/${REGION}/agent-engines/${ID}/playground?project=${PROJECT_ID}"
