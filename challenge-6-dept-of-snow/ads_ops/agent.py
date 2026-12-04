"""ADS operations hub: the agent that `adk web`, `adk eval` and Agent Runtime load.

The prompt version comes from ADS_PROMPT_VERSION (default v2, the revised
instructions). ads_ops_v1/ and ads_ops_v2/ pin a version for the evaluation.
"""

from .agent_factory import build_root_agent

root_agent = build_root_agent()
