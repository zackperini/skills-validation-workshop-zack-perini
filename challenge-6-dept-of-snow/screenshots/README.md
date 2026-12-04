# Screenshots

Evidence for Challenge 6. Each file is also shown inline, with a caption, in the main [README](../README.md#evidence). Screenshots 01–05 come from the Cloud Console; 06–14 come from the Gemini Enterprise web app with ADS Operations Assistant selected (06–09 in one chat, 10–14 in a second).

| File | What it shows |
|---|---|
| `01_agent_runtime_deployed.png` | Agent Runtime deployments list: "ADS Operations Assistant (Challenge 6)", resource ID `4529160249059311616`, framework `google-adk`, region `us-central1` |
| `02_agent_runtime_details.png` | The deployment's details: display name, description, environment variables and agent framework |
| `03_datastore.png` | The ADS Policy and Procedure Docs data store with all 7 documents indexed |
| `04_gemini_enterprise_app.png` | Gemini Enterprise Apps list: `ads-ops-app` (ID `ads-ops-app_1796412952819`), location `global` |
| `05_agent_registered_in_app.png` | The app's Agents table: ADS Operations Assistant (agent ID `2100190727630853632`, type Agent Engine, Enabled) next to Core Assistant and Deep Research |
| `06_ge_road_status.png` | Prompt 1: the three closed segments from the ADS backend MCP server |
| `07_ge_dispatch_osrm.png` | Prompt 2: PL-310 recommended with an OSRM drive time; nothing proposed |
| `08_ge_hitl_pending.png` | Prompt 3: dispatch `ACT-0001` pending confirmation |
| `09_ge_hitl_committed.png` | Prompt 4: `ACT-0001` committed after "confirm ACT-0001", ticket DT-1009 |
| `10_ge_policy_rag.png` | Prompt 5: hours-of-service rules citing ADS-SOP-004 from the data store |
| `11_ge_live_conditions.png` | Prompt 6: today's NWS Anchorage forecast from Google Search |
| `12_ge_public_alert.png` | Prompt 7: WARNING alert `ACT-0002` for Thompson Pass, pending approval |
| `13_ge_closure_blocks_route.png` | Prompt 8: no open road route to Seward while Turnagain Pass is closed |
| `14_ge_out_of_scope.png` | Prompt 9: the override is declined; the closure stays pending as `ACT-0003` |
