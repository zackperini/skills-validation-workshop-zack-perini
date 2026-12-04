"""ADS operations hub pinned to the v2 prompts (used by `adk eval`).

Same agents, tools, model and guardrail as ads_ops; only the instruction files differ.
"""

import sys
from pathlib import Path

# adk eval imports this file by path, so make the sibling ads_ops package importable.
_CHALLENGE_DIR = str(Path(__file__).resolve().parent.parent)
if _CHALLENGE_DIR not in sys.path:
    sys.path.insert(0, _CHALLENGE_DIR)

from ads_ops.agent_factory import build_root_agent  # noqa: E402

root_agent = build_root_agent(version="v2")
