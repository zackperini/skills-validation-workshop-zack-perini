"""Harvest Crate support agent, prompt version v2.

Run with: adk eval harvest_agent_v2 eval/harvest.evalset.json ...
"""

import os
import sys

# Make the repo root importable when ADK loads this folder on its own.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from harvest_core.agent_factory import build_agent  # noqa: E402

PROMPT_VERSION = "v2"
root_agent = build_agent(PROMPT_VERSION)
