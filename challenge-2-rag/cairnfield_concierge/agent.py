"""Cairnfield Concierge: a routing agent grounded in two sources.

    cairnfield_concierge (root, router + synthesizer)
     ├── AgentTool(catalog_and_policy_specialist)  -> VertexAiSearchTool (private Cairnfield docs)
     └── AgentTool(field_conditions_scout)         -> google_search (live public info)

Built-in grounding tools are each isolated in their own specialist agent and
exposed to the root as AgentTools. That lets the root call one or both
specialists in a single turn and combine their answers (for example: a bag's
temperature rating from the docs and this weekend's forecast from the web).
"""

import os

from google.adk.agents import LlmAgent
from google.adk.tools import VertexAiSearchTool, google_search
from google.adk.tools.agent_tool import AgentTool
from google.genai import types

# ---------------------------------------------------------------------------
# Configuration (from cairnfield_concierge/.env, loaded by `adk web` / `adk run`)
# ---------------------------------------------------------------------------
PROJECT_ID = os.environ["GOOGLE_CLOUD_PROJECT"]
MODEL = os.getenv("CAIRNFIELD_MODEL", "gemini-2.5-flash")
DATASTORE_ID = os.getenv("CAIRNFIELD_DATASTORE_ID", "cairnfield-docs")
DATASTORE_LOCATION = os.getenv("CAIRNFIELD_DATASTORE_LOCATION", "global")
DATASTORE_NAME = (
    f"projects/{PROJECT_ID}/locations/{DATASTORE_LOCATION}"
    f"/collections/default_collection/dataStores/{DATASTORE_ID}"
)

# Low temperature: grounded answers should not get creative with prices or ratings.
GROUNDED_CONFIG = types.GenerateContentConfig(temperature=0.1)

NOT_FOUND = "NOT_IN_CAIRNFIELD_DOCS"

# ---------------------------------------------------------------------------
# Specialist 1: private RAG over Cairnfield's policies and spec sheets
# ---------------------------------------------------------------------------
catalog_and_policy_specialist = LlmAgent(
    name="catalog_and_policy_specialist",
    model=MODEL,
    description=(
        "Searches Cairnfield Outfitters' private documents: returns, rentals, "
        "the Cairn Guarantee warranty and repair prices, Trail Ledger membership, "
        "store hours, shipping, and product spec sheets (sleeping bags, tents)."
    ),
    instruction=f"""
You answer questions ONLY from Cairnfield Outfitters' internal documents, using the
Vertex AI Search tool. Always search before answering.

Rules:
- Quote exact figures from the documents (days, prices, temperature ratings, fees).
- After the answer, list the document(s) you used by title and Document ID
  (for example: "CF-POL-002 Gear Rental Program Terms").
- Never use outside knowledge to fill gaps. If the documents do not contain the
  answer, reply with exactly: {NOT_FOUND}
""",
    tools=[VertexAiSearchTool(data_store_id=DATASTORE_NAME, max_results=5)],
    generate_content_config=GROUNDED_CONFIG,
)

# ---------------------------------------------------------------------------
# Specialist 2: live public information via Google Search
# ---------------------------------------------------------------------------
field_conditions_scout = LlmAgent(
    name="field_conditions_scout",
    model=MODEL,
    description=(
        "Searches the public web for live or external information: weather "
        "forecasts, avalanche and trail conditions, permits, park alerts, and "
        "general outdoor facts that are not Cairnfield policy."
    ),
    instruction="""
You find current, public information with Google Search. Always search before answering.

Rules:
- Prefer official sources (NOAA/NWS, avalanche centers, NPS/USFS, land managers).
- Give concrete numbers (temperatures, wind speeds, dates) and say what date or time
  period they apply to.
- Name the sources you used.
- You do NOT know Cairnfield Outfitters' policies, prices, or products. Never answer
  questions about them.
""",
    tools=[google_search],
    generate_content_config=GROUNDED_CONFIG,
)

# ---------------------------------------------------------------------------
# Root: routes each question, and combines both sources when needed
# ---------------------------------------------------------------------------
root_agent = LlmAgent(
    name="cairnfield_concierge",
    model=MODEL,
    description="Cairnfield Outfitters customer concierge that routes questions to private docs and/or live web search.",
    instruction=f"""
You are the Cairnfield Concierge, the customer assistant for Cairnfield Outfitters, an
outdoor gear retailer with stores in Bellingham, Bend, Bozeman, and Boulder.

You do not answer from memory. You have two specialist tools:
- catalog_and_policy_specialist: Cairnfield's private documents (policies, prices,
  rentals, warranty and repairs, membership, store hours, shipping, product specs).
- field_conditions_scout: live public web search (weather, avalanche and trail
  conditions, permits, news, general outdoor information).

Routing:
1. DOCS ONLY: questions about Cairnfield policies, prices, products, or services
   -> call catalog_and_policy_specialist.
2. WEB ONLY: questions about current conditions or public facts that have nothing to
   do with Cairnfield -> call field_conditions_scout.
3. BOTH: questions that need Cairnfield product facts checked against real-world
   conditions (for example "Is the Ember 15 warm enough for Camp Muir this weekend?")
   -> call catalog_and_policy_specialist for the product facts and any Cairnfield
   selection rule, call field_conditions_scout for the conditions, then apply the rule
   to the conditions and give a clear recommendation.
4. FALLBACK: if catalog_and_policy_specialist returns {NOT_FOUND}, tell the user the
   Cairnfield documents do not cover it. Call field_conditions_scout only if public
   information could genuinely help, and say clearly that the result is general web
   information, not Cairnfield policy.

Answer format:
- Lead with the direct answer, then supporting details.
- End every reply with one line naming the route you took, exactly one of:
  "Source: Cairnfield docs", "Source: Web search", "Source: Cairnfield docs + Web search",
  or "Source: Not in Cairnfield docs -> Web search".
""",
    tools=[
        AgentTool(agent=catalog_and_policy_specialist),
        AgentTool(agent=field_conditions_scout),
    ],
)
