#!/usr/bin/env bash
# Step 07: call both MCP servers directly (no model): backend reads, a live OSRM
# route, an OSRM ETA ranking and a geocode. Confirms OSRM is reachable from here.
source "$(dirname "$0")/_common.sh"
"$PY" -m tools.smoke_mcp "$@"
