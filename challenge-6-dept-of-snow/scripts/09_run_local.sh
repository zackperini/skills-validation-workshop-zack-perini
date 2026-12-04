#!/usr/bin/env bash
# Step 09: open the ADK dev UI. Pick "ads_ops" (current prompts, v2 by default),
# or ads_ops_v1 / ads_ops_v2 to compare prompt versions side by side.
source "$(dirname "$0")/_common.sh"
exec adk web --port "${PORT:-8000}" .
