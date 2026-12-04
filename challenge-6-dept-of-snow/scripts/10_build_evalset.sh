#!/usr/bin/env bash
# Step 10: validate eval/cases.yaml and build eval/ads_storm_response.evalset.json.
# Re-run after editing cases.yaml.
source "$(dirname "$0")/_common.sh"
"$PY" -m tools.build_evalset "$@"
