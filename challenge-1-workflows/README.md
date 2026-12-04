# Challenge 1: Building a Multi-Agent Workflow with ADK

**Agent:** Field Trip & Event Safety Planner. An ADK 2 graph workflow in which three specialist agents turn an organizer's event description (who, where, when, how many people) into a printable event safety plan. The organizer then approves the plan or asks for changes.

**What this challenge shows:**
- a multi-agent system built as an ADK graph `Workflow` with a routing entry node
- a research → validate → refine pipeline
- data passed between agents through session state
- a human-in-the-loop review step that pauses the workflow and asks whether the response is adequate

---

## For the grader

### Requirements and where to find the evidence

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 1 | A multi-agent system that responds to a user's request and generates suitable output | [`app/agent.py`](app/agent.py): root `Workflow` (`challenge_1_workflows`) with three `Agent` specialists: `logistics_research_agent`, `safety_audit_agent`, `plan_writer_agent`. The `intake` node routes each message (`new` request → research, `review` reply → decision) | [Screenshot 01](#1-agents-running-in-order-then-pausing-for-review) (workflow graph and the agents' output), [Screenshot 03](#3-approved-plan) (final plan) |
| 2 | A workflow that researches the user's request, validates it and refines it | **Research:** `logistics_research_agent` covers attendees, venue hazards, transport, weather, accessibility and permits.<br>**Validate:** `safety_audit_agent` checks the research against an 8-item safety checklist (RISK LEVEL, PASS/GAP per item, CORRECTIONS).<br>**Refine:** `plan_writer_agent` writes an 8-section plan that closes every gap | [Screenshot 01](#1-agents-running-in-order-then-pausing-for-review): graph path START → intake → research → audit → writer |
| 3 | Pass data between agents using session state | Each agent writes its result with `output_key`; the next agent reads it through `{placeholders}` in its instruction. Function nodes read and write `ctx.state` | [Screenshot 04](#4-session-state): `event_request`, `organizer_feedback` and `logistics_research` in the State panel; the event log in Screenshots 01–02 also shows `State: event_safety_plan` and `State: awaiting_review` updates |
| Bonus | Add human input and ask the user whether the response is adequate | `organizer_review` yields ADK's native `RequestInput`, which pauses the workflow. `check_organizer_decision` routes `approved` → `publish_plan`, or `revise` → back to `plan_writer_agent` with the feedback saved in `organizer_feedback` | [Screenshot 01](#1-agents-running-in-order-then-pausing-for-review) (review prompt), [Screenshot 02](#2-revised-plan-after-organizer-feedback) (revision, `2x` on the graph), [Screenshot 03](#3-approved-plan) (approved) |

### Run record

| Item | Value |
|---|---|
| Framework | Google ADK 2.11.0 (graph `Workflow`), scaffolded with `agents-cli` 1.10.0 |
| Model | `gemini-3.8-flash` through Agent Platform (Vertex AI), `global` location |
| Tested in | ADK playground (`agents-cli playground`) |
| Test conversation | 1. Event request (below)<br>2. Revision: `Add a buddy system, a low-tide timing window, and a rain cancellation deadline of 7am.`<br>3. `approve` |

Event request used for the screenshots:
```text
Plan a field trip for 28 fifth graders and 3 teachers to a coastal tide-pool park in March, leaving school by bus at 9am and returning by 2:30pm. Two students have nut allergies and one uses a wheelchair.
```

---

## Evidence

### 1. Agents running in order, then pausing for review
The graph on the left shows the path taken: `intake` → `logistics_research_agent` → `safety_audit_agent` → `plan_writer_agent` → `organizer_review`. The workflow is paused on `adk_request_input`, asking the organizer whether the plan is adequate.

![Agents running in order, then pausing for review](screenshots/01_agents_running_in_order.png)

### 2. Revised plan after organizer feedback
The organizer asked for changes instead of approving. The workflow took the `revise` route back to `plan_writer_agent` (marked `2x` on the graph) and paused for review again. The revised checklist now ends with the 7:00 AM go/no-go call.

![Revised plan after organizer feedback](screenshots/02_revised_plan_after_feedback.png)

### 3. Approved plan
After `approve`, the `approved` route ran `publish_plan` and the workflow reached END. The plan now includes the buddy system that was asked for.

![Approved event safety plan](screenshots/03_approved_event_safety_plan.png)

### 4. Session state
The State panel shows the values the agents passed to each other: the original `event_request`, the organizer's feedback, and the research notes the audit and writer agents read.

![Session state shared between agents](screenshots/04_session_state.png)

---

## How it works

```
START
  └─ intake (function: routes each message)
       ├─ "new" ──► logistics_research_agent ──► safety_audit_agent ──► plan_writer_agent
       │                 output_key:                 output_key:            output_key:
       │                 logistics_research          safety_audit           event_safety_plan
       │                                                                        │
       │                                                         organizer_review (RequestInput: pause)
       │                                                                        │
       └─ "review" (reply typed in chat) ──────────────────────► check_organizer_decision
                                                                   ├─ "approved" ──► publish_plan ──► END
                                                                   └─ "revise" ──► plan_writer_agent (with organizer_feedback)
```

| Node | Type | Job | Reads from state | Writes to state |
|---|---|---|---|---|
| `intake` | function | Starts a new plan, or routes a reply to a pending review | `awaiting_review` | `event_request` |
| `logistics_research_agent` | `Agent` | Researches attendees, venue hazards, transport, timing and weather, accessibility, requirements. Marks guesses "(assumed)" | `event_request` | `logistics_research` |
| `safety_audit_agent` | `Agent` | Audits the research against the 8-item checklist | `event_request`, `logistics_research` | `safety_audit` |
| `plan_writer_agent` | `Agent` | Writes the 8-section plan, closing every gap and applying feedback | all of the above, `organizer_feedback` | `event_safety_plan` |
| `organizer_review` | function (generator) | Pauses with `RequestInput` and asks for approval | `event_safety_plan` | `awaiting_review` |
| `check_organizer_decision` | function | Routes to `approved` or `revise` | the organizer's reply | `organizer_feedback` |
| `publish_plan` | function | Emits the approved plan | `event_safety_plan` | none |

### Design decisions
- **Graph `Workflow` rather than one large prompt.** Each stage has one job and a fixed order, so the safety audit always runs before the plan is written, and the graph view shows exactly which path a request took.
- **State through `output_key` and instruction placeholders.** Agents never parse each other's chat messages. Each one reads named state values, so the writer agent can use the original request, the research and the audit together.
- **Human review with `RequestInput`.** The pause needs no model call, so it is deterministic. The organizer can answer in the playground's reply box or type in the normal chat. The `intake` route handles typed replies, so both work.
- **Revision loops back only to the writer.** Feedback changes the plan, not the research, so a revision reruns one agent instead of three.

---

## Folder layout

```
challenge-1-workflows/
├── README.md               ← you are here
├── app/
│   ├── agent.py            ← the workflow, agents and routing (the Challenge 1 code)
│   ├── fast_api_app.py     ← scaffold: local server
│   └── app_utils/          ← scaffold: server helpers
├── screenshots/            ← playground evidence (01–04, see screenshots/README.md)
├── .env.example            ← project and location settings (copy to .env)
├── pyproject.toml, uv.lock ← dependencies
└── tests/, Dockerfile, GEMINI.md, agents-cli-manifest.yaml ← scaffold files from agents-cli, unchanged
```

`app/agent.py` is the only file written for this challenge. Everything else is generated by `agents-cli scaffold create`. The sample dataset in `tests/eval/` is the scaffold's default and is not part of this challenge (evaluation is covered in Challenge 4).

## How to run

From this folder, signed in with `gcloud auth application-default login`:

1. Copy `.env.example` to `.env` and set `GOOGLE_CLOUD_PROJECT`.
2. `agents-cli install`
3. `agents-cli playground`, then open the printed URL, choose `app`, and send the event request above.
