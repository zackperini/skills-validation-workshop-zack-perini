#!/usr/bin/env bash
# Step 01: check credentials, project, packages and (with --ping) model access.
#   bash scripts/01_preflight.sh          # quick
#   bash scripts/01_preflight.sh --ping   # also sends "OK?" to AGENT_MODEL and JUDGE_MODEL
source "$(dirname "$0")/_common.sh"
"$PY" -m tools.preflight "$@"
