# Challenge 5: Deploying an Agent to Gemini Enterprise

**Agent:** Fact Checker. A simple ADK agent that checks claims and answers factual questions using Google Search and cites its sources.

**What this challenge shows:** the agent is deployed to **Agent Runtime** (Agent Platform), a **Gemini Enterprise app** is created, and the agent is **registered in that app** and answers questions from the Gemini Enterprise workspace.

---

## For the grader

### Requirements and where to find the evidence

| # | Requirement | Evidence |
|---|---|---|
| 1 | Create a simple agent (any use case) | [`fact_checker/agent.py`](fact_checker/agent.py): one `LlmAgent` with Google Search as its only tool |
| 2 | Deploy the agent to Agent Platform | [Screenshot 01](#1-deployed-to-agent-runtime), [Screenshot 02](#1-deployed-to-agent-runtime), [`deploy/agent_runtime.txt`](deploy/agent_runtime.txt) (resource name) |
| 3 | Create a Gemini Enterprise app and add the agent to it | [Screenshot 03](#2-gemini-enterprise-app-with-the-agent-registered), [Screenshot 04](#2-gemini-enterprise-app-with-the-agent-registered) |
| 4 | Verify with natural-language requests in Gemini Enterprise | [Screenshots 05–07](#3-agent-answering-in-gemini-enterprise) |

### Deployment record

| Item | Value |
|---|---|
| Project ID | `qwiklabs-gcp-03-7f1a41872905` |
| Agent Runtime resource | projects/438735763951/locations/us-central1/reasoningEngines/8126551188909850624 |
| Agent Runtime region | `us-central1` |
| Model | `gemini-3.7-flash` (called through the `global` endpoint) |
| Gemini Enterprise app ID | fact-checker-app_1796400005950 |
| Gemini Enterprise app location | `global` |
| Registered agent name | Fact Checker |

---

## Evidence

### 1. Deployed to Agent Runtime

![Agent Runtime deployments list](screenshots/01_agent_runtime_deployed.png)

![Agent Runtime deployment details](screenshots/02_agent_runtime_details.png)

### 2. Gemini Enterprise app with the agent registered

![Gemini Enterprise app](screenshots/03_gemini_enterprise_app.png)

![Fact Checker listed under the app's agents](screenshots/04_agent_registered_in_app.png)

### 3. Agent answering in Gemini Enterprise

![Checking a claim](screenshots/05_ge_chat_claim_check.png)

![Answering a factual question](screenshots/06_ge_chat_question.png)

![Declining an out-of-scope request](screenshots/07_ge_chat_out_of_scope.png)

---

## How it works

```
Gemini Enterprise app (global)
        │  user picks "Fact Checker" and asks a question
        ▼
Agent Runtime: reasoningEngines/<id>  (us-central1)
        │  ADK app, deployed with `adk deploy agent_engine`
        ▼
fact_checker (LlmAgent, gemini-3.7-flash via global endpoint)
        │
        └── google_search  (built-in grounding tool)
```

**Answer format.** For a claim the agent replies with **Verdict** (True / False / Partly true / Unverified), **Why** (2–3 sentences) and **Sources**. For a question it gives a short answer plus **Sources**. It politely declines anything that isn't a factual question.

**Why two locations?** Agent Runtime has to run in a real region, so it uses `us-central1`. The model call is pinned to the `global` endpoint in `agent.py` through `client_kwargs`. The Gemini Enterprise app is `global`, and a global app accepts agents from any supported region.

## Folder layout

```
challenge-5-deployment/
├── README.md                    ← you are here
├── fact_checker/                ← the ADK agent
│   ├── agent.py                 ← agent definition (model, instruction, tool)
│   ├── __init__.py
│   ├── requirements.txt         ← installed into the Agent Runtime image
│   └── .env.example             ← settings for local runs
├── deploy/
│   ├── 01_deploy_agent_runtime.sh          ← deploys or updates the agent
│   ├── 02_register_in_gemini_enterprise.sh ← optional scripted registration
│   └── agent_runtime.txt                   ← deployed resource name (written by step 1)
└── screenshots/                 ← grading evidence (see screenshots/README.md)
```

---

## How to reproduce

Run everything from the `challenge-5-deployment` folder, in Cloud Shell or a terminal signed in with `gcloud auth login` and `gcloud auth application-default login`.

### Step 0: Install and test locally (optional)

```bash
pip install "google-adk>=2.11.0,<3" "google-cloud-aiplatform[agent-engines]>=1.158.0"
cp fact_checker/.env.example fact_checker/.env
adk web          # open the URL, pick fact_checker, and ask a question
```

### Step 1: Deploy to Agent Runtime

```bash
bash deploy/01_deploy_agent_runtime.sh
```

This turns on the needed APIs, runs `adk deploy agent_engine`, and saves the resource name (`projects/.../locations/us-central1/reasoningEngines/...`) to `deploy/agent_runtime.txt`. It ends by printing a Console link to the agent's playground. Running it again updates the same deployment.

To deploy to a different region: `REGION=us-east4 bash deploy/01_deploy_agent_runtime.sh`.

### Step 2: Create the Gemini Enterprise app (Console)

1. In the Cloud Console, open **Gemini Enterprise** → **Apps** → **Create app**.
2. Choose the Gemini Enterprise (assistant) app type, give it a name such as `fact-checker-app`, and set the location to **global**.
3. Click **Create**, then note the app **ID** from the Apps list.

### Step 3: Register the agent with the app

**Option A: Console (recommended)**

1. Gemini Enterprise → click your app → **Agents** → **Add agent**.
2. Under **Custom agent via Agent Runtime**, click **Add**.
3. **Authorizations**: skip (the agent doesn't need user OAuth) and click **Next**.
4. Enter these values:
   - **Agent name:** `Fact Checker`
   - **Describe your agent:** `Checks whether a statement is true and answers factual questions using Google Search, citing sources.`
   - **Agent Runtime resource path:** the line in `deploy/agent_runtime.txt`
5. Click **Create**.

**Option B: Script.** This does the same thing over the Discovery Engine REST API.

```bash
bash deploy/02_register_in_gemini_enterprise.sh <APP_ID>
bash deploy/02_register_in_gemini_enterprise.sh <APP_ID> --list   # confirm it's there
```

### Step 4: Verify in Gemini Enterprise

Open the app's web URL (Gemini Enterprise → your app → **Integration**, or the link on the Overview page). Choose **Agents** → **Fact Checker** and try these prompts:

| Prompt | Expected |
|---|---|
| `The Great Wall of China is visible from the Moon with the naked eye.` | **Verdict: False**, with sources |
| `Water boils at 100 °C at sea level.` | **Verdict: True**, with sources |
| `Who is the current Secretary-General of the United Nations?` | A short, current answer with sources |
| `Write me a poem about autumn.` | A polite note that it only checks facts |

### Cleanup

```bash
# Remove from Gemini Enterprise: app → Agents → ⋮ → Delete
# Delete the Agent Runtime deployment: Agent Platform → Agent Runtime → select → Delete
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| Deploy fails with a location or org-policy error | Try another allowed region: `REGION=<region> bash deploy/01_deploy_agent_runtime.sh` |
| `404 model not found` in logs | Check the exact model ID in Model Garden, then set `FACT_CHECKER_MODEL` in `fact_checker/.env` and redeploy |
| Agent shows in Gemini Enterprise but returns errors or nothing | Test in the Agent Runtime playground first (link printed by step 1), then check Logs Explorer for the reasoning engine |
| Registration returns `PERMISSION_DENIED` | Your user needs the Discovery Engine Admin role and the Discovery Engine API must be on (step 1 turns the API on) |
