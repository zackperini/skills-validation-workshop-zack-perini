#!/usr/bin/env bash
# Preflight: can THIS machine (Antigravity locally, or Cloud Shell) do the whole challenge?
# Checks gcloud auth, ADC, project, APIs, IAM permissions, and a live Gemini call.
# Usage: bash scripts/preflight.sh
source "$(dirname "$0")/_common.sh"

PASS=0; FAIL=0
ok()   { echo "  [PASS] $*"; PASS=$((PASS+1)); }
bad()  { echo "  [FAIL] $*"; FAIL=$((FAIL+1)); }

echo "== Cairnfield preflight =="
echo "Project: ${PROJECT_ID} | Model: ${MODEL} | Data store: ${DS_ID} (${DS_LOCATION})"

echo "-- CLI and credentials"
command -v gcloud >/dev/null && ok "gcloud installed ($(gcloud --version 2>/dev/null | head -1))" || bad "gcloud not installed"
ACCOUNT="$(gcloud config get-value account 2>/dev/null || true)"
[[ -n "${ACCOUNT}" ]] && ok "gcloud account: ${ACCOUNT}" || bad "no gcloud account (run: gcloud auth login)"
gcloud auth application-default print-access-token >/dev/null 2>&1 \
  && ok "Application Default Credentials present (needed by ADK)" \
  || bad "no ADC (run: gcloud auth application-default login && gcloud auth application-default set-quota-project ${PROJECT_ID})"
command -v adk >/dev/null && ok "adk CLI on PATH ($(adk --version 2>/dev/null || echo '?'))" || bad "adk not on PATH (pip install -r requirements.txt in a venv)"

echo "-- APIs"
ENABLED="$(gcloud services list --enabled --project "${PROJECT_ID}" --format='value(config.name)' 2>/dev/null || true)"
for svc in aiplatform.googleapis.com discoveryengine.googleapis.com storage.googleapis.com; do
  grep -qx "${svc}" <<<"${ENABLED}" && ok "${svc} enabled" || bad "${svc} NOT enabled (run: gcloud services enable ${svc})"
done

echo "-- IAM (testIamPermissions on the project)"
PERMS='["discoveryengine.dataStores.create","discoveryengine.documents.import","discoveryengine.servingConfigs.search","storage.buckets.create","storage.objects.create","aiplatform.endpoints.predict"]'
GRANTED="$(api POST "https://cloudresourcemanager.googleapis.com/v1/projects/${PROJECT_ID}:testIamPermissions" "{\"permissions\":${PERMS}}")"
for p in discoveryengine.dataStores.create discoveryengine.documents.import discoveryengine.servingConfigs.search storage.buckets.create storage.objects.create aiplatform.endpoints.predict; do
  grep -q "\"${p}\"" <<<"${GRANTED}" && ok "${p}" || bad "missing ${p}"
done

echo "-- Live Gemini call (${MODEL} via ${GOOGLE_CLOUD_LOCATION:-global})"
LOC="${GOOGLE_CLOUD_LOCATION:-global}"
if [[ "${LOC}" == "global" ]]; then VHOST="https://aiplatform.googleapis.com"; else VHOST="https://${LOC}-aiplatform.googleapis.com"; fi
RESP="$(api POST "${VHOST}/v1/projects/${PROJECT_ID}/locations/${LOC}/publishers/google/models/${MODEL}:generateContent" \
  '{"contents":[{"role":"user","parts":[{"text":"Reply with the single word: ready"}]}]}')"
if grep -q '"text"' <<<"${RESP}"; then ok "model responded"; else bad "model call failed: $(head -c 300 <<<"${RESP}")"; fi

echo "-- Data store (only after create_datastore.sh)"
DS="$(api GET "${DE_HOST}/v1/${DS_NAME}")"
grep -q "\"name\"" <<<"${DS}" && ok "data store exists: ${DS_NAME}" || echo "  [INFO] data store not created yet"

echo
echo "Result: ${PASS} passed, ${FAIL} failed."
if [[ ${FAIL} -eq 0 ]]; then
  echo "This machine can run the whole challenge."
else
  echo "Fix the failures above, or run the failing steps from Cloud Shell instead."
fi
