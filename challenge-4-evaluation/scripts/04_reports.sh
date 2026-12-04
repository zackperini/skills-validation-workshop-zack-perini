#!/usr/bin/env bash
# Stage 04: build every report from the saved results. Makes no model calls.
source "$(dirname "$0")/_common.sh"
log "Building reports"
"$PY" -m tools.build_reports "$@"
