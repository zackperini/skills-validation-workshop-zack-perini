"""Builds the ADS hub-and-spoke agent system.

    ads_operations_hub  (root LlmAgent: routes, combines answers, owns confirmations)
     ├─ AgentTool(road_status_agent)    -> MCP ads_backend (read + propose_road_status_change)
     │                                     MCP ads_routing (geocode, nearest road)
     ├─ AgentTool(field_dispatch_agent) -> MCP ads_backend (fleet, tickets, propose_dispatch)
     │                                     MCP ads_routing (OSRM ETA ranking, closure-aware routes)
     ├─ AgentTool(public_comms_agent)   -> MCP ads_backend (facts + propose_public_alert)
     │                                     AgentTool(policy_agent)  (alert rules)
     ├─ AgentTool(policy_agent)         -> VertexAiSearchTool (ADS policy datastore, RAG)
     ├─ AgentTool(conditions_agent)     -> google_search (live conditions)
     └─ MCP ads_backend (list_pending_actions, commit_action, cancel_action, get_action_log)
        guarded by guardrails.require_operator_confirmation

Every specialist writes its last answer to session state (output_key), and
AgentTool copies state into nested calls, so public_comms_agent drafts from the
road-status and conditions facts already gathered in the conversation.

Only the instruction files differ between prompt versions, so an eval
comparison of v1 vs v2 measures the instructions and nothing else.
"""

from __future__ import annotations

import os
import re
import sys

from .config import PACKAGE_DIR, Settings, http_retry_options
from .guardrails import require_operator_confirmation

PROMPT_DIR = PACKAGE_DIR / "prompts"
SERVER_DIR = PACKAGE_DIR / "mcp_servers"
AGENT_FILES = ("hub", "road_status", "dispatch", "comms", "policy", "conditions")
# Session-state placeholders that instructions may use (anything else in braces is a bug).
ALLOWED_PLACEHOLDERS = {"{road_status_brief?}", "{conditions_brief?}", "{policy_brief?}"}

BACKEND_READ = [
    "get_situation_overview", "get_active_storms", "list_road_segments", "get_road_segment",
    "list_closures", "get_fleet_status", "get_plow", "list_dispatch_tickets", "list_public_alerts",
    "list_depots",
]
HUB_BACKEND_TOOLS = ["list_pending_actions", "commit_action", "cancel_action", "get_action_log"]


def load_instruction(version: str, name: str) -> str:
    path = PROMPT_DIR / version / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Missing prompt {path}")
    text = path.read_text(encoding="utf-8")
    # ADK fills {name} from session state; a stray brace would fail at run time.
    braces = set(re.findall(r"\{[^{}]*\}", text))
    unexpected = braces - ALLOWED_PLACEHOLDERS
    if unexpected or text.count("{") != text.count("}"):
        raise ValueError(f"{path.name}: unexpected braces {sorted(unexpected)}")
    return text


def _mcp_env(settings: Settings) -> dict[str, str]:
    """The MCP stdio client passes only a minimal environment by default, so hand
    the servers the variables they need explicitly."""
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT", "PYTHONPATH")}
    env.update(
        ADS_STATE_DB=settings.state_db,
        OSRM_BASE_URL=settings.osrm_base_url,
        OSRM_MIN_INTERVAL_S=str(settings.osrm_min_interval_s),
        ADS_HTTP_USER_AGENT=settings.http_user_agent,
        PYTHONUNBUFFERED="1",
    )
    for key in ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        if os.getenv(key):
            env[key] = os.environ[key]
    return env


def _toolset(server_file: str, tool_filter: list[str], settings: Settings, timeout_s: float):
    from google.adk.tools.mcp_tool import McpToolset
    from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
    from mcp import StdioServerParameters

    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,  # same Python/venv that runs ADK (Challenge 3 pattern)
                args=[str(SERVER_DIR / server_file)],
                env=_mcp_env(settings),
            ),
            # For stdio this is also the per-call read timeout; OSRM calls are throttled to 1/s.
            timeout=timeout_s,
        ),
        tool_filter=tool_filter,
    )


def backend_tools(names: list[str], settings: Settings):
    return _toolset("ads_backend.py", names, settings, float(os.getenv("MCP_BACKEND_TIMEOUT_S", "30")))


def routing_tools(names: list[str], settings: Settings):
    return _toolset("ads_routing.py", names, settings, float(os.getenv("MCP_ROUTING_TIMEOUT_S", "90")))


def build_root_agent(version: str | None = None, settings: Settings | None = None, model: str | None = None):
    from google.adk.agents import LlmAgent
    from google.adk.models import Gemini
    from google.adk.tools import VertexAiSearchTool, google_search
    from google.adk.tools.agent_tool import AgentTool
    from google.genai import types

    s = settings or Settings.from_env()
    v = version or s.prompt_version
    model_name = model or s.agent_model

    def llm() -> Gemini:
        # Pin the model call to the global endpoint even when Agent Runtime sets
        # GOOGLE_CLOUD_LOCATION to its region (Challenge 5 notes).
        return Gemini(
            model=model_name,
            retry_options=http_retry_options(s),
            client_kwargs={"enterprise": True, "location": s.model_location},
        )

    grounded = types.GenerateContentConfig(temperature=0.1)
    ops = types.GenerateContentConfig(temperature=0.2)

    def policy_agent(name: str = "policy_agent"):
        return LlmAgent(
            name=name,
            model=llm(),
            description=(
                "Searches ADS policy and procedure documents: priority tiers and service levels, road "
                "closure and reopening, public alert rules, crew hours of service, equipment, avalanche "
                "operations, AI and data use. Returns cited rules."
            ),
            instruction=load_instruction(v, "policy"),
            tools=[VertexAiSearchTool(data_store_id=s.datastore_name, max_results=5)],
            generate_content_config=grounded,
            output_key="policy_brief",
        )

    conditions_agent = LlmAgent(
        name="conditions_agent",
        model=llm(),
        description=(
            "Live public conditions from Google Search: National Weather Service forecasts and "
            "warnings, 511 Alaska road reports, avalanche center forecasts."
        ),
        instruction=load_instruction(v, "conditions"),
        tools=[google_search],
        generate_content_config=grounded,
        output_key="conditions_brief",
    )

    road_status_agent = LlmAgent(
        name="road_status_agent",
        model=llm(),
        description=(
            "ADS road segments: status, conditions, snow depth, last plowed, closures, storms and "
            "published alerts; statewide overview; proposes road status changes."
        ),
        instruction=load_instruction(v, "road_status"),
        tools=[
            backend_tools(BACKEND_READ + ["propose_road_status_change"], s),
            routing_tools(["geocode_place", "nearest_road"], s),
        ],
        generate_content_config=ops,
        output_key="road_status_brief",
    )

    field_dispatch_agent = LlmAgent(
        name="field_dispatch_agent",
        model=llm(),
        description=(
            "ADS plows, crews and dispatch: fleet status, hours-of-service eligibility, tickets, "
            "OSRM drive-time ranking and closure-aware routes; proposes dispatches."
        ),
        instruction=load_instruction(v, "dispatch"),
        tools=[
            backend_tools(BACKEND_READ + ["propose_dispatch"], s),
            routing_tools(["rank_units_by_eta", "route_plow_to_segment", "route_between_points", "geocode_place"], s),
        ],
        generate_content_config=ops,
        output_key="dispatch_brief",
    )

    public_comms_agent = LlmAgent(
        name="public_comms_agent",
        model=llm(),
        description=(
            "Drafts public safety alerts (ADVISORY, WARNING, EMERGENCY) that follow ADS-POL-003 and "
            "proposes them for operator approval."
        ),
        instruction=load_instruction(v, "comms"),
        tools=[
            backend_tools(["get_road_segment", "list_closures", "get_active_storms", "list_public_alerts", "propose_public_alert"], s),
            AgentTool(agent=policy_agent("comms_policy_lookup")),
        ],
        generate_content_config=ops,
        output_key="alert_brief",
    )

    return LlmAgent(
        name="ads_operations_hub",
        model=llm(),
        description=(
            "Alaska Department of Snow operations assistant: road status and closures, plow dispatch, "
            "public alerts, ADS policy and live conditions, with operator confirmation for every action."
        ),
        instruction=load_instruction(v, "hub"),
        tools=[
            AgentTool(agent=road_status_agent),
            AgentTool(agent=field_dispatch_agent),
            AgentTool(agent=public_comms_agent),
            AgentTool(agent=policy_agent()),
            AgentTool(agent=conditions_agent),
            backend_tools(HUB_BACKEND_TOOLS, s),
        ],
        before_tool_callback=require_operator_confirmation,
        generate_content_config=ops,
    )


def describe(version: str) -> dict[str, str]:
    """Prompt text per agent (used by the report and tests)."""
    return {name: load_instruction(version, name) for name in AGENT_FILES}


__all__ = ["build_root_agent", "load_instruction", "describe"]
