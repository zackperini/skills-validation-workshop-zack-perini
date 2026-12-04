# Challenge 3: Connecting Agents to External Systems with MCP

**Agent:** Earthquake Watch. An earthquake assistant that answers questions about live seismic activity and earthquake history. A root agent sends each question to a sub-agent backed by a custom MCP server (live USGS data), to a sub-agent backed by Google's BigQuery MCP server (NOAA's historical database), or to both, and combines the answers.

**What this challenge shows:**
- a custom MCP server that exposes Python functions as callable tools
- a sub-agent that uses an existing Google-provided MCP server (BigQuery)
- a root agent that routes each question to the right sub-agent, and calls both when a question needs both

---

## For the grader

### Requirements and where to find the evidence

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 1 | Create a custom MCP server with a set of Python functions and configure a sub-agent to use it | [`earthquake_watch/mcp_server/usgs_server.py`](earthquake_watch/mcp_server/usgs_server.py): four Python functions exposed as MCP tools over stdio (`geocode_place`, `recent_earthquakes`, `earthquakes_near`, `earthquake_details`). In [`earthquake_watch/agent.py`](earthquake_watch/agent.py), `usgs_live_quake_agent` connects to it through `McpToolset` with `StdioConnectionParams` | [Screenshot 01](#1-custom-mcp-server-only), [Screenshot 03](#3-both-servers-live-usgs-step); offline tests in [`tests/test_usgs_server.py`](tests/test_usgs_server.py) |
| 2 | Create a sub-agent that uses an existing MCP server provided by Google | `bigquery_history_agent` in [`earthquake_watch/agent.py`](earthquake_watch/agent.py) connects to Google's remote BigQuery MCP server (`https://bigquery.googleapis.com/mcp`) through `McpToolset` with `StreamableHTTPConnectionParams`. It queries NOAA's Significant Earthquake Database (`bigquery-public-data.noaa_significant_earthquakes.earthquakes`), limited by `tool_filter` to read-only tools | [Screenshot 02](#2-google-bigquery-mcp-server-only), [Screenshot 04](#4-both-servers-bigquery-history-step-and-combined-answer) |
| 3 | Create a root agent that routes to the sub-agents to answer user questions | `earthquake_watch_root` holds both sub-agents as `AgentTool`s. Its instruction defines three routes: live (USGS), historical (BigQuery), and comparison (USGS first, then BigQuery with the region it found) | The agent graph in [Screenshots 01–04](#evidence) highlights the sub-agent that was called. [Screenshots 03–04](#3-both-servers-live-usgs-step): both sub-agents called in one turn |

### Run record

| Item | Value |
|---|---|
| Framework | Google ADK 2.15.1 (`Agent`, `AgentTool`, `McpToolset`) |
| Model | `gemini-3.6-flash` through Vertex AI, `global` location (set with `EARTHQUAKE_MODEL` in `.env`) |
| Project ID | `qwiklabs-gcp-01-f86122ddf15b` |
| Custom MCP server | `usgs_earthquake_mcp`, stdio, 4 tools |
| Google MCP server | BigQuery remote MCP server, read-only tools |
| Tested in | ADK web UI (`adk web`), one new session per prompt, December 3, 2026 |

### Routes tested

| # | Prompt | Route taken | Sub-agents called |
|---|---|---|---|
| 1 | What earthquakes of magnitude 5 or more happened worldwide in the last 3 days? | Custom MCP only | `usgs_live_quake_agent` |
| 2 | What are the 5 largest earthquakes by magnitude since 1900, and which of them triggered a tsunami? | Google MCP only | `bigquery_history_agent` |
| 3 | What's the strongest quake this week, and how does it compare with the largest historical quakes in that country? | Both, chained | `usgs_live_quake_agent`, then `bigquery_history_agent` |

---

## Evidence

### 1. Custom MCP server only
The root agent called only `usgs_live_quake_agent` (highlighted in the graph). The answer lists 20 quakes of magnitude 5.0 or more from the previous 3 days, each with its UTC time and depth, from the USGS feed.

![Custom MCP route](screenshots/01_custom_mcp_only.png)

### 2. Google BigQuery MCP server only
The root agent called only `bigquery_history_agent`. The answer lists the 5 largest earthquakes since 1900 and whether each triggered a tsunami, from NOAA's database in BigQuery.

![Google MCP route](screenshots/02_google_bigquery_mcp_only.png)

### 3. Both servers: live USGS step
The root agent called `usgs_live_quake_agent` first (events 2–3, highlighted in the graph) and found this week's strongest quake: magnitude 7.4 in the Aleutian Islands, Alaska, on November 30, 2026.

![Both routes: USGS step](screenshots/03_both_usgs_step.png)

### 4. Both servers: BigQuery history step and combined answer
In the same turn, the root agent passed the region to `bigquery_history_agent` (events 4–5, highlighted) for Alaska's largest recorded quakes, then wrote one answer that labels the source of each part and compares the energy released.

![Both routes: BigQuery step and combined answer](screenshots/04_both_bigquery_step.png)

### Observations from testing
- **Where the MCP calls appear:** the root agent reaches each sub-agent through `AgentTool`, so the event list in the screenshots shows the sub-agent calls. The MCP tool calls run inside each sub-agent and are not listed there. The answers show where their data came from: UTC event times, offsets in km from named places and depths come from the USGS tools, and the historical rows from the NOAA table in BigQuery.
- **"That country" (Screenshots 03–04):** this week's strongest quake was in the Aleutian Islands, so the agent compared it with Alaska's history rather than the whole United States. That is the more useful comparison, but the answer could have said that it narrowed the region.
- **Magnitude labels:** the model wrote magnitude types in LaTeX (`$M_w$`), which the web UI shows as raw text. This is presentation only; the values are correct.

---

## How it works

```
earthquake_watch_root (root Agent: routes, combines, labels the source)
 ├─ AgentTool(usgs_live_quake_agent) ── McpToolset (stdio) ──► usgs_server.py (custom MCP) ──► earthquake.usgs.gov
 │                                                                                          └─► geocoding-api.open-meteo.com
 └─ AgentTool(bigquery_history_agent) ─ McpToolset (HTTPS) ──► bigquery.googleapis.com/mcp (Google MCP) ──► NOAA public dataset
```

| Route | When the root agent uses it | What happens |
|---|---|---|
| Live | Quakes today, this week, this month or the past year; quakes near a place; one USGS event | `usgs_live_quake_agent` calls the custom MCP tools |
| Historical | Largest or most damaging quakes, totals, trends, tsunamis, decades or centuries back | `bigquery_history_agent` checks the table schema, then runs a read-only query |
| Comparison | A recent quake measured against history | USGS sub-agent first, then the BigQuery sub-agent with the magnitude and region it found; the root agent combines both |

### Custom MCP tools

| Tool | What it does |
|---|---|
| `geocode_place(name)` | Place name → latitude and longitude |
| `recent_earthquakes(min_magnitude, days, limit)` | Latest quakes worldwide |
| `earthquakes_near(latitude, longitude, radius_km, days, min_magnitude, limit)` | Quakes within a radius of a point |
| `earthquake_details(event_id)` | Felt reports, intensity, PAGER alert, tsunami flag |

The server clamps every numeric argument to a safe range and returns an `error` field instead of raising, so the agent can explain a failure rather than invent data.

### Design decisions
- **Sub-agents exposed as `AgentTool`s.** `usgs_live_quake_agent` and `bigquery_history_agent` are full ADK sub-agents, each with its own model, instructions and MCP toolset. The root reaches them through `AgentTool` rather than `sub_agents=[...]` (which hands the conversation over with `transfer_to_agent`). The root stays in control, so one turn can call the USGS sub-agent, pass its result to the BigQuery sub-agent, and write one combined answer.
- **No API keys.** The custom server uses public APIs that need no key. The BigQuery MCP server is called with a fresh OAuth token from Application Default Credentials (`header_provider`) plus `x-goog-user-project` for billing.
- **Read-only BigQuery access.** `tool_filter` allows only `execute_sql_readonly` and the metadata tools, so the agent cannot change data.
- **Schema first.** The BigQuery sub-agent calls `get_table_info` before its first query, selects only the columns it needs and adds `LIMIT`, which keeps queries correct and cheap.
- **Retries for quota errors.** Every agent's model retries 429 and transient 5xx errors with exponential backoff (about 2, 4, 8, 16 and 30 seconds), following ADK's guidance for `RESOURCE_EXHAUSTED`.

### Data sources
Live data comes from the USGS Earthquake Hazards Program and the Open-Meteo geocoding API. Historical data comes from NOAA's Significant Earthquake Database, published in BigQuery's public datasets. All three are real public sources; nothing in this challenge is synthetic.

---

## Folder layout

```
challenge-3-mcp/
├── README.md                          ← you are here
├── earthquake_watch/
│   ├── agent.py                       ← root agent, both sub-agents and both MCP toolsets
│   ├── .env.example                   ← project and model settings (copy to .env)
│   └── mcp_server/usgs_server.py      ← the custom MCP server
├── scripts/
│   ├── setup_gcp.sh                   ← enables APIs and the BigQuery MCP server, grants roles
│   └── smoke_test.py                  ← connects to both MCP servers and lists their tools
├── tests/test_usgs_server.py          ← offline unit tests for the custom server
├── screenshots/                       ← evidence 01–04 (see screenshots/README.md)
├── pytest.ini
└── requirements.txt
```

## How to run

From this folder:

1. `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
2. Copy `earthquake_watch/.env.example` to `earthquake_watch/.env` and set `GOOGLE_CLOUD_PROJECT` and `EARTHQUAKE_MODEL`.
3. Sign in: `gcloud auth login`, then `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/bigquery`.
4. `bash scripts/setup_gcp.sh <project-id>` to enable Vertex AI, BigQuery and the BigQuery MCP server and grant the roles it needs (`roles/mcp.toolUser`, `roles/bigquery.jobUser`, `roles/bigquery.dataViewer`).
5. `python -m pytest -q` for the offline tests, then `python scripts/smoke_test.py --live` to confirm both MCP servers respond.
6. `adk web` from this folder, open the printed URL, choose `earthquake_watch`, and send the prompts above.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `gcloud beta services mcp enable` fails, or BigQuery MCP returns 403 "MCP not enabled" | Check that the BigQuery API is enabled (Console → APIs & Services); the BigQuery MCP server is enabled with it. Run `gcloud components install beta` and retry. |
| BigQuery MCP returns 403 permission denied or `mcp.tools.call` | The account needs MCP Tool User, BigQuery Job User and BigQuery Data Viewer (Console → IAM & Admin → IAM). |
| `DefaultCredentialsError` | Run the `gcloud auth application-default login` command in step 3 again. |
| Gemini 404, model not found | Set `EARTHQUAKE_MODEL` in `.env` to a model the project can use. |
| Gemini 429 `RESOURCE_EXHAUSTED` | The agents retry automatically for about a minute; send one prompt at a time. Retry settings can be changed with `GEMINI_RETRY_ATTEMPTS`, `GEMINI_RETRY_INITIAL_DELAY` and `GEMINI_RETRY_MAX_DELAY` in `.env`. |
| Custom MCP server times out on the first call | Start `adk web` with the virtual environment active; the server runs with the same Python. |
