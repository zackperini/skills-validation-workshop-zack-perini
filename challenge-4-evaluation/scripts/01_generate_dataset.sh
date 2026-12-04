#!/usr/bin/env bash
# Stage 01: check access to Gemini, then have Gemini draft the eval cases.
# Rerunning only regenerates categories that are not cached yet; pass --force to redo all.
source "$(dirname "$0")/_common.sh"

log "Preflight: credentials, project and model access"
"$PY" -m tools.preflight --ping

log "Generating eval cases with Gemini"
"$PY" -m tools.generate_evalset "$@"

cat <<'MSG'

Review eval/cases.json now: fix any wrong reference answers or rubrics, delete
weak cases, add your own. Then run:  scripts/01_freeze_dataset.sh
MSG
