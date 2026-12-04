#!/usr/bin/env bash
# Deploy step 03: let the Agent Runtime service agent search the ADS policy data store.
# The policy_agent's VertexAiSearchTool runs as the Agent Runtime service agent,
# which needs Discovery Engine access. Idempotent. Run after the first deploy
# (the service agent is created then).
source "$(dirname "$0")/../scripts/_common.sh"

NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
SA="service-${NUMBER}@gcp-sa-aiplatform-re.iam.gserviceaccount.com"
log "Granting roles to ${SA}"
for role in roles/discoveryengine.viewer roles/aiplatform.user; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${SA}" --role="${role}" --condition=None --quiet >/dev/null \
    && echo "  ok  ${role}" \
    || echo "  !!  ${role} failed (if the account does not exist yet, deploy first, then re-run)"
done
echo "Next: bash deploy/04_test_agent_runtime.sh"
