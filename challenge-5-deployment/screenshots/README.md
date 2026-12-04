# Screenshots

Evidence for Challenge 5. Each file is also shown inline, with a caption, in the main [README](../README.md#evidence). Screenshots 01–04 come from the Cloud Console; 05–07 come from the Gemini Enterprise web app with Fact Checker selected.

| File | What it shows |
|---|---|
| `01_agent_runtime_deployed.png` | Agent Runtime deployments list: "Fact Checker (Challenge 5)", resource ID `8126551188909850624`, framework `google-adk`, region `us-central1` |
| `02_agent_runtime_details.png` | The deployment's details: display name, description, environment variables and agent framework |
| `03_gemini_enterprise_app.png` | Gemini Enterprise Apps list: `fact-checker-app` (ID `fact-checker-app_1796400005950`), location `global` |
| `04_agent_registered_in_app.png` | The app's Agents table: Fact Checker (agent ID `13063716423783098743`, type Agent Engine, Enabled) next to Core Assistant and Deep Research |
| `05_ge_chat_claim_check.png` | A claim checked in Gemini Enterprise: **Verdict: False**, why, and sources. The URL contains Fact Checker's agent ID |
| `06_ge_chat_question.png` | A factual question answered with sources |
| `07_ge_chat_out_of_scope.png` | A request for a poem, declined: the agent only checks facts |
