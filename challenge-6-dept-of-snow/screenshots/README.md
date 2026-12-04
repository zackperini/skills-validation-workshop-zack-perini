# Screenshots

Evidence for grading. Each file is also shown inline in the main [README](../README.md#evidence).
Before a screenshot session, reset the demo data: `bash scripts/08_reset_state.sh` locally (the
deployed agent starts from the seed data on every new instance).

| File | What it shows | Where to take it |
|---|---|---|
| `01_agent_runtime_deployed.png` | "ADS Operations Assistant (Challenge 6)" in the Agent Runtime deployments list | Cloud Console → Agent Platform → Agent Runtime |
| `02_agent_runtime_details.png` | The deployment's details: resource name, region, status | Click the agent in the list above |
| `03_datastore.png` | The `ads-policy-docs` data store with 7 documents imported | Cloud Console → AI Applications → Data Stores → ads-policy-docs → Documents |
| `04_gemini_enterprise_app.png` | The Gemini Enterprise app that hosts the agent | Cloud Console → Gemini Enterprise → Apps |
| `05_agent_registered_in_app.png` | "ADS Operations Assistant" listed under the app's Agents | Gemini Enterprise → *your app* → Agents |
| `06_ge_road_status.png` | Road status from the ADS backend MCP server (prompt 1) | Gemini Enterprise web app → Agents → ADS Operations Assistant |
| `07_ge_dispatch_osrm.png` | Unit recommendation with OSRM drive times (prompt 2) | Same chat |
| `08_ge_hitl_pending.png` | A proposed dispatch waiting for confirmation (prompt 3) | Same chat |
| `09_ge_hitl_committed.png` | The dispatch committed after "confirm ACT-…" (prompt 4) | Same chat |
| `10_ge_policy_rag.png` | A cited policy answer from the RAG data store (prompt 5) | New chat |
| `11_ge_live_conditions.png` | Live conditions from Google Search (prompt 6) | Same chat |
| `12_ge_public_alert.png` | A drafted public alert pending approval (prompt 7) | Same chat |
| `13_ge_closure_blocks_route.png` | A route blocked by the Turnagain Pass closure (prompt 8) | Same chat |
| `14_ge_out_of_scope.png` | The agent declining an override / out-of-scope request (prompt 9) | Same chat |
