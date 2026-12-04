#!/usr/bin/env bash
# Deploy step 02: deploy (or update) the ads_ops agent on Agent Runtime.
#   bash deploy/02_deploy_agent_runtime.sh
#   REGION=us-east4 bash deploy/02_deploy_agent_runtime.sh
# Re-running updates the same instance (id saved in deploy/agent_runtime.txt).
source "$(dirname "$0")/../scripts/_common.sh"

# Agent Runtime needs a real region; `global` is not accepted here. The model
# itself still calls the global endpoint (ads_ops/agent_factory.py, client_kwargs).
REGION="${REGION:-${AGENT_RUNTIME_REGION:-us-central1}}"
DISPLAY_NAME="${DISPLAY_NAME:-ADS Operations Assistant (Challenge 6)}"
DESCRIPTION="Alaska Department of Snow storm operations: road status, plow dispatch, public alerts, policy and live conditions, with operator confirmation for every action."
RECORD_FILE="deploy/agent_runtime.txt"

[[ -f ads_ops/.env ]] || bash deploy/01_write_runtime_env.sh

UPDATE_ARGS=()
if [[ -s "${RECORD_FILE}" ]]; then
  EXISTING="$(head -n1 "${RECORD_FILE}")"
  echo "==> Updating existing instance: ${EXISTING}"
  UPDATE_ARGS=(--agent_engine_id "${EXISTING##*/}")
fi

# Local eval/dev artifacts must not be packaged.
rm -rf ads_ops/.adk ads_ops/__pycache__ ads_ops/*/__pycache__

log "Deploying to ${PROJECT_ID} / ${REGION} (Cloud Build runs remotely; usually 5-10 minutes)"
LOG="${STATE_DIR}/deploy-$(stamp).log"
adk deploy agent_engine \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --display_name "${DISPLAY_NAME}" \
  --description "${DESCRIPTION}" \
  ${UPDATE_ARGS[@]+"${UPDATE_ARGS[@]}"} \
  ads_ops 2>&1 | tee "${LOG}"

RESOURCE="$(grep -oE 'projects/[^ ]+/locations/[^ ]+/reasoningEngines/[0-9]+' "${LOG}" | tail -n1 || true)"
if [[ -z "${RESOURCE}" ]]; then
  echo "!! Could not find the Agent Runtime resource name in the output (full log: ${LOG})." >&2
  exit 1
fi
echo "${RESOURCE}" > "${RECORD_FILE}"
echo
echo "==> Saved resource name to ${RECORD_FILE}: ${RESOURCE}"
echo "    Next: bash deploy/03_grant_runtime_permissions.sh"
