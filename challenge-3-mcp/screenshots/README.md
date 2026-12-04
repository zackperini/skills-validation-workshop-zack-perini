# Screenshots

Evidence for Challenge 3. Each file is also shown inline in the main [README](../README.md#evidence). Each prompt was run in a new session of the ADK web UI.

| File | What it shows |
|---|---|
| `01_custom_mcp_only.png` | Custom MCP route: `usgs_live_quake_agent` highlighted in the graph; magnitude 5+ quakes from the last 3 days with UTC times and depths from the USGS |
| `02_google_bigquery_mcp_only.png` | Google MCP route: `bigquery_history_agent` highlighted; the 5 largest quakes since 1900 and their tsunami flags from the NOAA table in BigQuery |
| `03_both_usgs_step.png` | Both routes, events 2–3: the root agent calls `usgs_live_quake_agent` first (highlighted) to find this week's strongest quake |
| `04_both_bigquery_step.png` | Both routes, same turn, events 4–6: the root agent passes the region to `bigquery_history_agent` (highlighted) and combines both answers |
