#!/usr/bin/env bash
# Step 08: put the simulated ADS backend back to the seed data (clears pending
# and committed actions). Use before a demo, a screenshot session or an eval run.
#   bash scripts/08_reset_state.sh            # the default state file (local adk web)
#   ADS_STATE_DB=/path/x.db bash scripts/08_reset_state.sh
source "$(dirname "$0")/_common.sh"
"$PY" ads_ops/mcp_servers/backend_store.py --reset ${ADS_STATE_DB:+--db "$ADS_STATE_DB"}
