#!/usr/bin/env bash
# Stage 01b: validate the reviewed cases and build eval/harvest.evalset.json.
source "$(dirname "$0")/_common.sh"
log "Validating eval/cases.json and building the ADK eval set"
"$PY" -m tools.freeze_evalset
