"""Earthquake Watch: an ADK multi-agent system that uses two MCP servers.

  earthquake_watch_root            (root agent: routes and combines answers)
    |-- usgs_live_quake_agent      -> custom MCP server (stdio, ./mcp_server/usgs_server.py)
    |-- bigquery_history_agent     -> Google's remote BigQuery MCP server
                                      (https://bigquery.googleapis.com/mcp)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import google.auth
from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.models import Gemini
from google.adk.tools.agent_tool import AgentTool
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import (
    StdioConnectionParams,
    StreamableHTTPConnectionParams,
)
from google.auth.transport.requests import Request
from google.genai import types
from mcp import StdioServerParameters

AGENT_DIR = Path(__file__).resolve().parent
load_dotenv(AGENT_DIR / ".env")

# --------------------------------------------------------------------------
# Google Cloud / model configuration
# --------------------------------------------------------------------------
BQ_SCOPES = [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/bigquery",
]
_credentials, _adc_project = google.auth.default(scopes=BQ_SCOPES)
PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT") or _adc_project
if not PROJECT_ID:
    raise RuntimeError(
        "No Google Cloud project found. Set GOOGLE_CLOUD_PROJECT in "
        "earthquake_watch/.env or run `gcloud config set project <id>`."
    )
os.environ.setdefault("GOOGLE_CLOUD_PROJECT", PROJECT_ID)
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "True")

MODEL = os.getenv("EARTHQUAKE_MODEL", "gemini-3.8-flash")


# Client-side retries for 429 RESOURCE_EXHAUSTED (and transient 5xx), per
# https://adk.dev/agents/models/google-gemini/ ("set retry options on the
# model adapter"). Exponential backoff: ~2s, 4s, 8s, 16s, 30s between tries,
# so the last retry lands after the per-minute quota window has reset.
RETRY_OPTIONS = types.HttpRetryOptions(
    attempts=int(os.getenv("GEMINI_RETRY_ATTEMPTS", "6")),  # incl. first try
    initial_delay=float(os.getenv("GEMINI_RETRY_INITIAL_DELAY", "2")),
    exp_base=2.0,
    max_delay=float(os.getenv("GEMINI_RETRY_MAX_DELAY", "30")),
    jitter=1.0,  # spread out retries from the 3 agents
    http_status_codes=[429, 500, 502, 503, 504],
)


def _model() -> Gemini:
    return Gemini(model=MODEL, retry_options=RETRY_OPTIONS)


# --------------------------------------------------------------------------
# Sub-agent 1: custom MCP server (live USGS data), launched over stdio
# --------------------------------------------------------------------------
USGS_SERVER = AGENT_DIR / "mcp_server" / "usgs_server.py"

usgs_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,  # same Python/venv that runs ADK
            args=[str(USGS_SERVER)],
        ),
        timeout=30.0,
    )
)

usgs_live_quake_agent = Agent(
    name="usgs_live_quake_agent",
    model=_model(),
    description=(
        "Live and recent earthquake activity from the USGS: latest quakes "
        "worldwide, quakes near a place, and details for a USGS event id."
    ),
    instruction="""
You report LIVE and RECENT earthquake activity (roughly the last year) using
the USGS tools.

- If the user names a place, call geocode_place first to get coordinates,
  then call earthquakes_near. For a country, geocode its capital or a major
  city and use a large radius (1000-2000 km).
- Use recent_earthquakes for "what's happening worldwide" questions.
- Use earthquake_details when you have an event_id and need felt reports,
  intensity, PAGER alert or tsunami information.
- Always give magnitude, location, UTC time and depth. Mention the tsunami
  flag or PAGER alert when present. Say that the data comes from the USGS.
- If a tool returns an "error" field, say what failed; do not invent data.
""",
    tools=[usgs_toolset],
)


# --------------------------------------------------------------------------
# Sub-agent 2: Google-provided remote MCP server (BigQuery)
# --------------------------------------------------------------------------
BIGQUERY_MCP_URL = "https://bigquery.googleapis.com/mcp"
HISTORY_TABLE = "bigquery-public-data.noaa_significant_earthquakes.earthquakes"


def bigquery_auth_headers(_context=None) -> dict[str, str]:
    """Fresh OAuth headers for every MCP session (tokens expire after ~1h)."""
    if not _credentials.valid:
        _credentials.refresh(Request())
    return {
        "Authorization": f"Bearer {_credentials.token}",
        "x-goog-user-project": PROJECT_ID,
    }


bigquery_toolset = McpToolset(
    connection_params=StreamableHTTPConnectionParams(
        url=BIGQUERY_MCP_URL,
        timeout=60.0,
    ),
    header_provider=bigquery_auth_headers,
    # Read-only tools only: the agent can never modify data.
    tool_filter=[
        "list_dataset_ids",
        "list_table_ids",
        "get_dataset_info",
        "get_table_info",
        "execute_sql_readonly",
    ],
)

bigquery_history_agent = Agent(
    name="bigquery_history_agent",
    model=_model(),
    description=(
        "Historical significant earthquakes (2150 BC to present) from NOAA's "
        "database in BigQuery: deaths, damage, tsunamis, rankings and trends."
    ),
    instruction=f"""
You answer HISTORICAL earthquake questions with BigQuery, using the NOAA
Significant Earthquake Database public table:

    `{HISTORY_TABLE}`

Rules:
1. Before your first query in a conversation, call get_table_info on
   project `bigquery-public-data`, dataset `noaa_significant_earthquakes`,
   table `earthquakes` to confirm the column names. Use only columns that
   exist.
2. Run queries with execute_sql_readonly. When the tool asks for a project,
   use the billing project `{PROJECT_ID}` (the table itself lives in
   `bigquery-public-data`).
3. Write GoogleSQL. Select only the columns you need, never SELECT *,
   and always add LIMIT (25 or less) unless you are aggregating.
4. Compare text case-insensitively, e.g. UPPER(country) = 'JAPAN', and use
   UPPER(location_name) LIKE '%ALASKA%' for regions or cities.
5. Report the SQL you ran in one line, then the results as a short table or
   list. Say the data comes from NOAA via BigQuery. Do not invent rows.
""",
    tools=[bigquery_toolset],
)


# --------------------------------------------------------------------------
# Root agent: routes to the two sub-agents and combines their answers
# --------------------------------------------------------------------------
root_agent = Agent(
    name="earthquake_watch_root",
    model=_model(),
    description="Earthquake Watch assistant: live USGS data plus NOAA history.",
    instruction="""
You are Earthquake Watch, an assistant for earthquake questions. You have two
specialists, available as tools:

- usgs_live_quake_agent: anything happening NOW or recently (today, this
  week, this month, the past year), quakes near a place, or details about a
  specific USGS event id.
- bigquery_history_agent: anything HISTORICAL (decades or centuries back):
  deadliest or largest quakes, totals, trends, rankings, damage, tsunamis.

Routing:
- Recent/live question -> usgs_live_quake_agent only.
- Historical question -> bigquery_history_agent only.
- Comparison ("how does this week's quake compare to history?") -> call
  usgs_live_quake_agent first, then pass the relevant magnitude, country or
  region to bigquery_history_agent, then combine both answers.
- Greetings or questions unrelated to earthquakes: answer briefly yourself
  and explain what you can help with.

Write the final answer yourself: clear, concise, and say which source
(USGS live data or NOAA history in BigQuery) each fact came from.
""",
    tools=[
        AgentTool(agent=usgs_live_quake_agent),
        AgentTool(agent=bigquery_history_agent),
    ],
)
