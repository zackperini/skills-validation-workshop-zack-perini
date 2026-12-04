#!/usr/bin/env bash
# Step 13: unit tests (offline, no model calls) and, with --integration, live tests
# that call the agent through ADK (needs credentials and model quota).
#   bash scripts/13_tests.sh
#   bash scripts/13_tests.sh --integration
source "$(dirname "$0")/_common.sh"
mkdir -p results/tests
"$PY" -m pytest tests/unit -q --junitxml=results/tests/unit.xml
if [[ "${1:-}" == "--integration" ]]; then
  export ADS_STATE_DB="${STATE_DIR}/integration.db"
  "$PY" -m pytest tests/integration -q -m integration --junitxml=results/tests/integration.xml
fi
