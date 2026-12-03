# ruff: noqa
"""Challenge 1: Field Trip & Event Safety Planner (multi-agent graph workflow).

An organizer describes an outing (who, where, when, how many people). Three
specialist agents research the logistics, audit them against a safety
checklist, and refine everything into a final event safety plan. The
organizer then approves the plan or asks for changes (human-in-the-loop).

Graph:
  START -> intake ─ "new" -> logistics_research_agent -> safety_audit_agent
        -> plan_writer_agent -> organizer_review (pauses for the user)
        -> check_organizer_decision
  intake ─ "review" (organizer typed a reply to a pending review) -> check_organizer_decision
  check_organizer_decision ─ "approved" -> publish_plan
                           └ "revise"   -> plan_writer_agent (applies organizer feedback)

Session state shared between agents:
  event_request       (written by intake)
  logistics_research  (output_key of logistics_research_agent)
  safety_audit        (output_key of safety_audit_agent)
  event_safety_plan   (output_key of plan_writer_agent)
  organizer_feedback  (written by check_organizer_decision)
"""

from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.events import Event, RequestInput
from google.adk.models import Gemini
from google.adk.workflow import Workflow
from google.genai import types


MODEL = "gemini-3.8-flash"


def _model() -> Gemini:
    return Gemini(model=MODEL, retry_options=types.HttpRetryOptions(attempts=3))


# --- Step 0: intake router ----------------------------------------------------
def intake(ctx, node_input: str):
    """Starts a new plan, or routes the organizer's reply to a pending review."""
    if ctx.state.get("awaiting_review"):
        return Event(route="review", output=node_input)
    ctx.state["event_request"] = node_input
    ctx.state["organizer_feedback"] = ""
    return Event(route="new", output=node_input)


# --- Step 1: research ---------------------------------------------------------
logistics_research_agent = Agent(
    name="logistics_research_agent",
    model=_model(),
    description="Researches the logistics of a planned field trip or event.",
    instruction="""You are an event logistics researcher for schools, clubs and community groups.
The organizer's event request is:
{event_request}

Research and summarize the logistics as labeled bullet points:
- ATTENDEES: group size, ages, whether minors are involved, supervision needs
- VENUE: type of location, typical capacity, known hazards (water, heights, traffic, crowds)
- TRANSPORT: likely travel mode, distance/time, loading and drop-off points
- TIMING & WEATHER: date/season, typical weather risks for that place and time
- ACCESSIBILITY: mobility, dietary, medical or sensory considerations to plan for
- REQUIREMENTS: permits, bookings, insurance, consent forms that are usually needed
If the request leaves out a detail, state a reasonable assumption and mark it "(assumed)".
Do not write the final plan; only the research notes.""",
    output_key="logistics_research",
)


# --- Step 2: validate (safety audit) ------------------------------------------
safety_audit_agent = Agent(
    name="safety_audit_agent",
    model=_model(),
    description="Audits the logistics research against an event safety checklist.",
    instruction="""You are a cautious safety officer reviewing an event before it is approved.
Event request:
{event_request}

Logistics research to audit:
{logistics_research}

Check the research against this safety checklist:
1. Adult-to-participant supervision ratio is stated and appropriate for the ages
2. Signed consent / waivers are planned when minors or risky activities are involved
3. Emergency plan: nearest hospital, first-aid kit, trained first aider, emergency contacts
4. Medical needs and allergies are collected in advance
5. Transport is licensed/insured and seat belts or headcounts are covered
6. Weather or venue hazards have a contingency (indoor backup, cancellation trigger)
7. Accessibility needs are addressed
8. Lost-person / separation procedure and a meeting point are defined

Return exactly these sections:
RISK LEVEL: LOW, MEDIUM or HIGH
CHECKLIST: one line per item, marked PASS, GAP or N/A with a short reason
CORRECTIONS: anything in the research that is wrong, unrealistic or unsupported (or "none")""",
    output_key="safety_audit",
)


# --- Step 3: refine -----------------------------------------------------------
plan_writer_agent = Agent(
    name="plan_writer_agent",
    model=_model(),
    description="Writes the final event safety plan, closing every audit gap.",
    instruction="""You write clear, practical safety plans that organizers can print and hand out.
Event request:
{event_request}

Logistics research:
{logistics_research}

Safety audit (close every GAP and apply every CORRECTION):
{safety_audit}

Organizer feedback on your previous draft (apply it if present):
{organizer_feedback?}

Write the EVENT SAFETY PLAN with these headings:
1. Event Overview (what, where, when, who, overall risk level)
2. Staffing & Supervision
3. Transport & Schedule (timeline from departure to return)
4. Hazards & Controls (hazard -> control measure)
5. Medical, Accessibility & Allergies
6. Emergency Procedures (contacts, nearest hospital, lost-person plan, meeting point)
7. Weather & Cancellation Plan
8. Pre-Event Checklist (checkbox list of tasks with who/when)
Keep it concise and specific. Use placeholders like [Lead Chaperone Phone] for unknown details.""",
    output_key="event_safety_plan",
)


# --- Step 4 (bonus): organizer review -----------------------------------------
def organizer_review(ctx, event_safety_plan: str):
    """Pauses the workflow and asks the organizer to approve the plan."""
    ctx.state["awaiting_review"] = True
    yield RequestInput(
        message=(
            "Does this safety plan look adequate for your event? Reply 'approve' "
            "to finalize it, or tell me what to change."
        ),
        payload={"event_safety_plan": event_safety_plan},
    )


_APPROVALS = {"approve", "approved", "yes", "y", "ok", "looks good", "lgtm"}


def check_organizer_decision(ctx, node_input: str):
    """Routes to publish on approval, or back to the plan writer with feedback."""
    ctx.state["awaiting_review"] = False
    reply = (node_input or "").strip()
    if reply.lower().rstrip(".!") in _APPROVALS:
        return Event(route="approved")
    return Event(route="revise", state={"organizer_feedback": reply})


def publish_plan(event_safety_plan: str):
    """Emits the approved plan as the final message."""
    return Event(message=f"✅ APPROVED EVENT SAFETY PLAN\n\n{event_safety_plan}")


root_agent = Workflow(
    # Keep in sync with create_params.root_agent_name in agents-cli-manifest.yaml.
    name="challenge_1_workflows",
    edges=[
        ("START", intake),
        (intake, {"new": logistics_research_agent, "review": check_organizer_decision}),
        (
            logistics_research_agent,
            safety_audit_agent,
            plan_writer_agent,
            organizer_review,
            check_organizer_decision,
        ),
        (check_organizer_decision, {"approved": publish_plan, "revise": plan_writer_agent}),
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)