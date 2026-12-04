# Skills Validation Workshop: Mission-Ready Agents (Zack Perini)

Work for the six challenges of the Mission-Ready Agents: Skills Validation Workshop, built with Google ADK and Gemini on Google Cloud. Each folder is a self-contained project with its own README. Each challenge's README opens with a **For the grader** section that maps each requirement to its code and evidence.

| # | Challenge | Folder | Agent | Evidence |
|---|---|---|---|---|
| 1 | Building a Multi-Agent Workflow with ADK | [`challenge-1-workflows`](challenge-1-workflows/) | Field Trip & Event Safety Planner: research → safety audit → plan writer graph workflow with human review | [README](challenge-1-workflows/README.md#for-the-grader), [screenshots](challenge-1-workflows/screenshots/) |
| 2 | Integrating RAG and Google Search into an Agent | [`challenge-2-rag`](challenge-2-rag/) | Cairnfield Concierge: routes customer questions to a Vertex AI Search data store, Google Search, or both | [README](challenge-2-rag/README.md#for-the-grader), [screenshots](challenge-2-rag/screenshots/) |
| 3 | Connecting Agents to External Systems with MCP | [`challenge-3-mcp`](challenge-3-mcp/) | Earthquake Watch: routes questions to a custom USGS MCP server, Google's BigQuery MCP server, or both | [README](challenge-3-mcp/README.md#for-the-grader), [screenshots](challenge-3-mcp/screenshots/) |
| 4 | Evaluating Agent Performance with the Agent Evaluation API | [`challenge-4-evaluation`](challenge-4-evaluation/) | Harvest Crate support agent, evaluated with `adk eval`: baseline vs revised instructions | [README](challenge-4-evaluation/README.md#for-the-grader), [comparison report](challenge-4-evaluation/reports/comparison_report.md), [all reports](challenge-4-evaluation/reports/) |
| 5 | Deploying an Agent to Gemini Enterprise | [`challenge-5-deployment`](challenge-5-deployment/) | Fact Checker, deployed to Agent Runtime and registered in Gemini Enterprise | [README](challenge-5-deployment/README.md#for-the-grader), [screenshots](challenge-5-deployment/screenshots/) |
| 6 | Agentic Field Operations for the Alaska Department of Snow | [`challenge-6-dept-of-snow`](challenge-6-dept-of-snow/) | ADS Operations Assistant: hub-and-spoke agents with MCP, RAG, Google Search, evaluation and Gemini Enterprise deployment | [README](challenge-6-dept-of-snow/README.md#for-the-grader), [screenshots](challenge-6-dept-of-snow/screenshots/), [eval reports](challenge-6-dept-of-snow/reports/) |

All company names, agencies and data in these projects are fictional or synthetic unless a README says otherwise. Credentials are not committed: each project has a `.env.example` showing the settings it needs.
