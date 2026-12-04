#!/usr/bin/env bash
# Step 12: build the evaluation reports from saved results (no model calls).
#   bash scripts/12_reports.sh              # reports for v1 and v2, plus the v1 -> v2 comparison
#   bash scripts/12_reports.sh v2 v2-lite   # compare any two labels (baseline first)
source "$(dirname "$0")/_common.sh"
"$PY" -m tools.build_reports "${1:-v1}" "${2:-v2}"
