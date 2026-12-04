# Challenge 3: Earthquake Watch (ADK + MCP)

An ADK multi-agent system that connects to **two MCP servers**:

| Requirement | How it's met |
|---|---|
| Custom MCP server with Python functions, used by a sub-agent | `earthquake_watch/mcp_server/usgs_server.py` exposes 4 Python functions as MCP tools over stdio (live data from the USGS, no API key). Used by `usgs_live_quake_agent`. |
| Sub-agent using an existing Google-provided MCP server | `bigquery_history_agent` uses the remote **BigQuery MCP server** (`https://bigquery.googleapis.com/mcp`), read-only tools only, to query NOAA's Significant Earthquake Database (`bigquery-public-data.noaa_significant_earthquakes.earthquakes`). |
| Root agent that routes to the sub-agents | `earthquake_watch_root` routes each question to its two sub-agents, which are wrapped as ADK `AgentTool`s: live questions go to `usgs_live_quake_agent`, historical ones to `bigquery_history_agent`, and comparison questions call both in order so one answer can combine them. |

```
earthquake_watch_root  (Gemini, root)
 ├── usgs_live_quake_agent  ──stdio──▶  usgs_server.py (custom MCP)  ──▶ earthquake.usgs.gov
 │                                                                   └─▶ geocoding-api.open-meteo.com
 └── bigquery_history_agent ──HTTPS──▶  bigquery.googleapis.com/mcp (Google MCP) ──▶ NOAA public dataset
```

### Custom MCP tools

| Tool | What it does |
|---|---|
| `geocode_place(name)` | Place name → latitude/longitude |
| `recent_earthquakes(min_magnitude, days, limit)` | Latest quakes worldwide |
| `earthquakes_near(latitude, longitude, radius_km, days, min_magnitude, limit)` | Quakes near a point |
| `earthquake_details(event_id)` | Felt reports, intensity, PAGER alert, tsunami flag |

## Project layout

```
challenge-3-mcp/
├── earthquake_watch/          # the ADK agent package (shown in the Playground)
│   ├── agent.py               # root agent + 2 sub-agents + MCP toolsets
│   ├── .env.example           # copy to .env
│   └── mcp_server/usgs_server.py   # custom MCP server
├── scripts/setup_gcp.sh       # one-time gcloud setup
├── scripts/smoke_test.py      # checks both MCP connections
├── tests/test_usgs_server.py  # offline unit tests
├── screenshots/               # Playground screenshots for grading
└── requirements.txt
```

---

## Run it from Antigravity

Every step below runs in the Antigravity terminal (**Terminal → New Terminal**) after you open the `challenge-3-mcp` folder. Steps marked **🌐 CONSOLE** need a browser.

### 0. 🌐 CONSOLE: get your lab project and sign in
1. Start the lab in **Cloud Skills** and note the **project ID** and the **student username/password**.
2. Keep the lab console tab open. The `gcloud` sign-ins below open a browser, and you must sign in with the **lab student account**, not your personal one.

> Antigravity needs the Google Cloud CLI on your machine (`gcloud --version`). If it's missing, install it from cloud.google.com/sdk, or do steps 1–2 in Cloud Shell and copy the project over.

### 1. Sign in with gcloud
```bash
gcloud auth login                       # lab student account
gcloud config set project YOUR_PROJECT_ID
gcloud auth application-default login \
  --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/bigquery
```

### 2. Enable APIs and the BigQuery MCP server, and grant roles
```bash
bash scripts/setup_gcp.sh YOUR_PROJECT_ID
```
This runs:
- `gcloud services enable aiplatform.googleapis.com bigquery.googleapis.com`
- `gcloud beta services mcp enable bigquery.googleapis.com`
- grants `roles/mcp.toolUser`, `roles/bigquery.jobUser` and `roles/bigquery.dataViewer` to you
- sets the ADC quota project

On Windows without Git Bash, run those `gcloud` commands one by one.

### 3. Python environment
```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp earthquake_watch/.env.example earthquake_watch/.env
# edit earthquake_watch/.env -> set GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID
```

### 4. Check both MCP connections
```bash
python -m pytest -q                  # offline tests for the custom server
python scripts/smoke_test.py         # lists tools from BOTH MCP servers
python scripts/smoke_test.py --live  # also calls USGS for real
```
Expected result: `[OK] Custom USGS MCP (stdio): 4 tools …` and `[OK] Google BigQuery MCP (remote): 4–5 tools …` (the read-only tools allowed by the filter)

### 5. Run the Agent Playground
```bash
adk web          # run from the challenge-3-mcp folder, NOT inside earthquake_watch/
```
Open http://localhost:8000, pick **earthquake_watch**, and try the prompts below. The **Events / Trace** tab shows each routing step and MCP tool call, which is useful in screenshots.

### 6. Screenshots and GitHub
1. Save 3–4 screenshots into `screenshots/`: one live question, one historical question, one combined question, and the trace view showing the MCP tool calls.
2. Commit and push from Antigravity's Source Control panel, or:
   ```bash
   git init && git add . && git commit -m "Challenge 3: Earthquake Watch (ADK + MCP)" && git branch -M main
   git remote add origin https://github.com/YOUR_USER/YOUR_REPO.git
   git push -u origin main
   ```
   `.env` is ignored by git and will not be pushed.

---

## Test prompts

| Route | Prompt |
|---|---|
| Custom MCP only | *What earthquakes of magnitude 5 or more happened worldwide in the last 3 days?* |
| Custom MCP (geocode → near) | *Any earthquakes near Anchorage, Alaska in the past month?* |
| Custom MCP (details) | *Give me the details on the biggest one, including felt reports.* |
| BigQuery MCP only | *What are the 5 largest earthquakes by magnitude since 1900, and which of them triggered a tsunami?* |
| BigQuery MCP only | *How many significant earthquakes with tsunamis has Japan had since 1900?* |
| Both, chained | *What's the strongest quake this week, and how does it compare with the largest historical quakes in that country?* |
| Root only | *Hi, what can you do?* |

---

## 🌐 If something fails (Console fallbacks)

| Symptom | Fix |
|---|---|
| `gcloud beta services mcp enable` errors, or BigQuery MCP returns 403 *MCP not enabled* | 🌐 **Console → APIs & Services → Enabled APIs**: make sure **BigQuery API** is on (the BigQuery MCP server is enabled together with it). Retry the command after `gcloud components install beta`. |
| BigQuery MCP returns 403 *permission denied* / `mcp.tools.call` | 🌐 **Console → IAM & Admin → IAM** → your student account → add **MCP Tool User**, **BigQuery Job User**, **BigQuery Data Viewer**. Lab accounts may not be allowed to edit IAM; if so, an account with IAM admin rights on the project must grant these roles. |
| `DefaultCredentialsError` | Re-run `gcloud auth application-default login …` (step 1). |
| Gemini 404 / model not found | Set `EARTHQUAKE_MODEL` in `.env` to a model your project can use (check 🌐 **Console → Vertex AI → Model Garden**). |
| BigQuery agent uses wrong column names | 🌐 *(optional)* open **BigQuery Studio**, search `noaa_significant_earthquakes`, check the schema. The agent is told to call `get_table_info` first. |
| Custom MCP times out on first call | The server is started with the same Python as ADK; make sure the venv is active when running `adk web`. |

## Design notes
- **Auth for the Google MCP server:** `header_provider` gets a fresh OAuth token from Application Default Credentials for every session and adds `x-goog-user-project` for billing/quota, so no API key is stored anywhere.
- **Safety:** the BigQuery toolset is limited by `tool_filter` to read-only tools (`execute_sql_readonly`, metadata tools). The agent can't modify data.
- **Cost:** the NOAA table is small (a few thousand rows), and the agent is told to select only the columns it needs and add `LIMIT`.
- **Why the sub-agents are wrapped as `AgentTool`s:** `usgs_live_quake_agent` and `bigquery_history_agent` are full ADK sub-agents, each with its own model, instructions and MCP toolset. The root reaches them through `AgentTool` rather than `sub_agents=[...]` (which hands the conversation over with `transfer_to_agent`). With `AgentTool`, the root stays in control, so a single turn can call the USGS sub-agent, pass its result to the BigQuery sub-agent, and write one combined answer. The routing decision and each sub-agent's MCP tool calls are visible separately in the Playground trace.