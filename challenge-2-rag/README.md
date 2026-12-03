# Challenge 2: RAG + Google Search — Cairnfield Concierge

A multi-agent ADK system for **Cairnfield Outfitters**, a fictional outdoor gear retailer. A root
agent routes each customer question to private company documents (RAG on Vertex AI Search), to live
Google Search, or to **both**, and combines the results.

## Architecture

```
cairnfield_concierge (root: router + synthesizer)
 ├── AgentTool(catalog_and_policy_specialist) → VertexAiSearchTool → Cairnfield data store
 └── AgentTool(field_conditions_scout)        → google_search
```

| Route | Example | What happens |
|---|---|---|
| Docs only | "Can I return a used sleeping bag?" | RAG answers from CF-POL-001 |
| Web only | "What's the avalanche forecast for Snoqualmie Pass today?" | Google Search |
| **Both** | "Is the Ember 15 warm enough for Camp Muir this weekend?" | RAG gives the bag's comfort rating and Cairnfield's selection rule; Search gives the forecast; the root applies the rule |
| Fallback | "Do you price-match REI?" | RAG returns `NOT_IN_CAIRNFIELD_DOCS`; the root says so and, if useful, labels any web info as non-policy |

Every answer ends with a `Source:` line, so the route is visible in the Playground.

Design notes:
- Each built-in grounding tool lives in its own specialist, exposed via `AgentTool`. This avoids
  built-in-tool mixing limits and lets the root call both specialists in one turn.
- The RAG specialist returns a fixed `NOT_IN_CAIRNFIELD_DOCS` token, so the fallback is deterministic.
- Low temperature on the specialists keeps prices and ratings exact.

## Corpus (`data/cairnfield-docs/`)

8 synthetic documents (generated for this lab) containing deliberately unusual facts that a model
could not guess, which proves answers come from retrieval: a 47-day return window, "Field-Tested"
returns, rental rates and the avalanche-kit briefing rule, the 7-year Cairn Guarantee, ISO comfort
and limit ratings with a "comfort ≥ 10°F below the low" rule, tent wind ratings, Trail Ledger tiers,
store hours, and shipping.

The setup script imports them with a **metadata manifest** (JSONL with `title`, `doc_type`, and `doc_id`
in `structData`), not as raw files.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp cairnfield_concierge/.env.example cairnfield_concierge/.env   # set GOOGLE_CLOUD_PROJECT, CAIRNFIELD_MODEL

gcloud auth login
gcloud auth application-default login
gcloud config set project <lab-project-id>
gcloud auth application-default set-quota-project <lab-project-id>

bash scripts/preflight.sh          # checks auth, APIs, IAM, a live model call
bash scripts/create_datastore.sh   # bucket + data store + import + smoke test
```

## Run

```bash
adk web          # from the repo root, then pick "cairnfield_concierge"
```

## Test prompts (for the Playground screenshots)

1. **Docs:** "I used my Ember 15 on one trip and it's too warm. Can I still return it, and is there a fee?"
2. **Docs:** "I want to rent an avalanche kit for Saturday in Bozeman. What does it cost for the weekend, and is there anything I need to do first?"
3. **Web:** "What's the current avalanche danger rating near Snoqualmie Pass?"
4. **Both:** "I'm camping at Camp Muir on Mount Rainier this weekend. Is the Ember 15 warm enough, or should I get the Drift 0?"
5. **Both:** "Will the Ridgeback 2 handle the wind forecast at Bend's Tumalo Mountain this Saturday?"
6. **Fallback:** "Do you price-match REI?"

Screenshots are in `screenshots/`.
