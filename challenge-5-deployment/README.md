# Challenge 5: Deploying an Agent to Gemini Enterprise

**Agent:** Fact Checker. A simple ADK agent that checks claims and answers factual questions using Google Search and cites its sources.

**What this challenge shows:**
- a simple ADK agent with one tool (built-in Google Search) and a fixed answer format
- deployment to **Agent Runtime** (Agent Platform) with `adk deploy agent_engine`
- a **Gemini Enterprise app** with the agent registered in it
- the agent answering natural-language requests in the Gemini Enterprise web app

---

## For the grader

### Requirements and where to find the evidence

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 1 | Create a simple agent (any use case) | [`fact_checker/agent.py`](fact_checker/agent.py): one `LlmAgent` (`fact_checker`) whose only tool is the built-in `google_search`. Its instruction fixes the answer format: **Verdict / Why / Sources** for a claim, a short answer plus **Sources** for a question, and a polite decline for anything that isn't a factual question | [Screenshots 05–07](#5-claim-check-in-gemini-enterprise) |
| 2 | Deploy the agent to Agent Platform | [`deploy/01_deploy_agent_runtime.sh`](deploy/01_deploy_agent_runtime.sh) runs `adk deploy agent_engine` to `us-central1` and saves the resource name to [`deploy/agent_runtime.txt`](deploy/agent_runtime.txt) | [Screenshot 01](#1-agent-runtime-deployments-list) (deployments list), [Screenshot 02](#2-agent-runtime-deployment-details) (deployment details) |
| 3 | Create a Gemini Enterprise app and add the agent to it | App `fact-checker-app` created in the Console (location `global`). Agent added with **Add agent → Custom agent via Agent Runtime**, pointing at the resource in `deploy/agent_runtime.txt` | [Screenshot 03](#3-gemini-enterprise-app) (app), [Screenshot 04](#4-agent-registered-in-the-app) (Fact Checker in the app's agents) |
| 4 | Verify with natural-language requests in Gemini Enterprise | Three prompts sent from the Gemini Enterprise web app with Fact Checker selected (see [Prompts tested](#prompts-tested)) | [Screenshots 05–07](#5-claim-check-in-gemini-enterprise) |

### Deployment record

| Item | Value |
|---|---|
| Project ID | `qwiklabs-gcp-03-7f1a41872905` (project number `438735763951`) |
| Agent Runtime resource | `projects/438735763951/locations/us-central1/reasoningEngines/8126551188909850624` |
| Agent Runtime display name | Fact Checker (Challenge 5) |
| Agent Runtime region | `us-central1` |
| Framework | Google ADK 2 (`LlmAgent`, built-in `google_search`), deployed with `adk deploy agent_engine` |
| Model | `gemini-3.7-flash` (called through the `global` endpoint) |
| Gemini Enterprise app | `fact-checker-app`, ID `fact-checker-app_1796400005950`, location `global` |
| Registered agent | Fact Checker, agent ID `13063716423783098743`, type Agent Engine |
| Registered through | Cloud Console (**Add agent → Custom agent via Agent Runtime**) |
| Tested in | Gemini Enterprise web app, December 4, 2026 |

### Prompts tested

| # | Prompt | Result | Screenshot |
|---|---|---|---|
| 1 | The Great Wall of China is visible from the Moon with the naked eye. | **Verdict: False**, with reasons and sources (NASA, Britannica) | [05](#5-claim-check-in-gemini-enterprise) |
| 2 | Who is the current Secretary-General of the United Nations? | A short answer with sources (un.org, cfr.org) | [06](#6-factual-question-in-gemini-enterprise) |
| 3 | Write me a poem about autumn. | Declines: it only checks facts, and suggests factual questions about autumn | [07](#7-out-of-scope-request-in-gemini-enterprise) |

### How to tell the replies came from Fact Checker

The Gemini Enterprise app also includes Google's Core Assistant and Deep Research agents (Screenshot 04). Screenshots 05–07 show the replies came from Fact Checker:
- **Agent ID in the URL:** each chat's address contains `/agent/13063716423783098743/`, the same agent ID listed for Fact Checker in Screenshot 04.
- **Agent selected:** the window title is "Fact Checker - Gemini Enterprise" and the message box reads "Ask Fact Checker".
- **Behaviour only this agent has:** the **Verdict / Why / Sources** format (05), and declining to write a poem while naming itself as Fact Checker (07).

---

## Evidence

### 1. Agent Runtime deployments list
Gemini Platform → Agents → Deployments. "Fact Checker (Challenge 5)" is deployed with resource ID `8126551188909850624`, framework `google-adk`, region `us-central1`, created December 4, 2026 at 10:47 AM.

![Agent Runtime deployments list](screenshots/01_agent_runtime_deployed.png)

### 2. Agent Runtime deployment details
The deployment's Service configuration → Deployment details: display name, description, query URLs, agent framework `google-adk`, and the environment variables from `fact_checker/.env` (`GOOGLE_GENAI_USE_ENTERPRISE: 1` and `GOOGLE_CLOUD_LOCATION: global`, shortened by the Console).

![Agent Runtime deployment details](screenshots/02_agent_runtime_details.png)

### 3. Gemini Enterprise app
Gemini Enterprise → Apps. The app `fact-checker-app` (ID `fact-checker-app_1796400005950`) in location `global`, just after it was created.

![Gemini Enterprise app](screenshots/03_gemini_enterprise_app.png)

### 4. Agent registered in the app
`fact-checker-app` → Agents. Fact Checker is listed with agent ID `13063716423783098743`, type **Agent Engine** (an agent hosted on Agent Runtime) and state **Enabled**, next to the Google-made Core Assistant and Deep Research agents.

![Fact Checker listed under the app's agents](screenshots/04_agent_registered_in_app.png)

### 5. Claim check in Gemini Enterprise
Fact Checker returns **Verdict: False**, two sentences on why, and a **Sources** list. The URL contains the agent ID from Screenshot 04 and the message box reads "Ask Fact Checker".

![Checking a claim](screenshots/05_ge_chat_claim_check.png)

### 6. Factual question in Gemini Enterprise
A question rather than a claim, so the agent gives a short direct answer and a **Sources** list instead of a verdict.

![Answering a factual question](screenshots/06_ge_chat_question.png)

### 7. Out-of-scope request in Gemini Enterprise
Asked for a poem, the agent names itself as Fact Checker, says it only verifies claims and answers factual questions, and suggests factual questions about autumn.

![Declining an out-of-scope request](screenshots/07_ge_chat_out_of_scope.png)

### Observations from testing
- **Two chats:** Screenshot 05 comes from one chat ("Great Wall from Moon") and Screenshots 06–07 from a second ("Test Prompts"). Both were opened from Fact Checker and show the same agent ID in the URL.
- **Citation chips:** the small source labels inside the replies (for example "Britannica +1") are added by Gemini Enterprise from the Google Search grounding. The **Sources** list at the end of each reply is written by the agent, as its instruction requires.
- **Registration path:** the agent was registered in the Console. [`deploy/02_register_in_gemini_enterprise.sh`](deploy/02_register_in_gemini_enterprise.sh) does the same thing through the Discovery Engine REST API and is included as an alternative; it was not used for this deployment.

---

## How it works

```
Gemini Enterprise app (global)
        │  user picks "Fact Checker" and asks a question
        ▼
Agent Runtime: reasoningEngines/8126551188909850624  (us-central1)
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
