# Challenge 2: Integrating RAG and Google Search into an Agent

**Agent:** Cairnfield Concierge. A customer assistant for Cairnfield Outfitters, a fictional outdoor gear retailer. A root agent sends each question to the company's private documents (RAG on a Vertex AI Search data store), to live Google Search, or to both, and combines the answers.

**What this challenge shows:**
- a RAG data store built from synthetic company documents
- two grounding sub-agents: private document search and Google Search
- a root agent that routes each question to the right source, calls both when a question needs both, and says when the documents do not cover a question

---

## For the grader

### Requirements and where to find the evidence

| # | Requirement | Implementation | Evidence |
|---|---|---|---|
| 1 | Create a RAG data store | 8 synthetic documents in [`data/cairnfield-docs`](data/cairnfield-docs). [`scripts/create_datastore.sh`](scripts/create_datastore.sh) uploads them to Cloud Storage, creates the Vertex AI Search data store `cairnfield-docs` and imports the documents with a metadata manifest (`title`, `doc_type`, `doc_id`) | [Screenshot 04](#4-both-sources-product-facts-from-the-data-store): the data store's response cites Document ID `CF-SPEC-004`. [Screenshots 01–02](#1-docs-only-return-policy): answers contain facts that exist only in the documents |
| 2 | Configure sub-agents for private search and Google Search | [`cairnfield_concierge/agent.py`](cairnfield_concierge/agent.py): `catalog_and_policy_specialist` uses `VertexAiSearchTool`; `field_conditions_scout` uses the built-in `google_search` tool. Each grounding tool sits in its own agent | Private search: [Screenshots 01, 02, 04](#1-docs-only-return-policy). Google Search: [Screenshots 03, 05](#3-web-only-live-avalanche-information) |
| 3 | Create a root agent that routes questions to the appropriate tool | `cairnfield_concierge` holds both specialists as `AgentTool`s. Its instruction defines four routes: docs only, web only, both, and a fallback when the documents do not cover the question. Every reply ends with a `Source:` line naming the route | The agent graph in [Screenshots 01–03 and 06](#1-docs-only-return-policy) highlights the specialist that was called. [Screenshots 04–05](#4-both-sources-product-facts-from-the-data-store): both specialists called in one turn |

### Run record

| Item | Value |
|---|---|
| Framework | Google ADK 2.15.1 (`LlmAgent`, `AgentTool`, `VertexAiSearchTool`, `google_search`) |
| Model | Configured through CAIRNFIELD_MODEL in .env through Vertex AI, `global` location |
| Project ID | `qwiklabs-gcp-01-f86122ddf15b` |
| RAG data store | `cairnfield-docs` (Vertex AI Search, `global`), 8 documents |
| Tested in | ADK web UI (`adk web`), one new session per prompt, December 3, 2026 |

### Routes tested

| # | Prompt | Route taken | `Source:` line |
|---|---|---|---|
| 1 | I used my Ember 15 on one trip and it's too warm. Can I still return it, and is there a fee? | Docs only | Cairnfield docs |
| 2 | I want to rent an avalanche kit for Saturday in Bozeman. What does it cost for the weekend, and is there anything I need to do first? | Docs only | Cairnfield docs |
| 3 | What's the current avalanche danger rating near Snoqualmie Pass? | Web only | Web search |
| 4 | I'm camping at Camp Muir on Mount Rainier this weekend. Is the Ember 15 warm enough, or should I get the Drift 0? | Both | Cairnfield docs + Web search |
| 5 | Do you price-match REI? | Fallback: docs searched, no answer found | Not in Cairnfield docs -> Web search |

---

## Evidence

### 1. Docs only: return policy
The root agent called only `catalog_and_policy_specialist` (highlighted in the graph). The answer gives the 21-day Field-Tested window, the $12 sanitation fee and the limit of 3 returns a year, all from document `CF-POL-001`.

![Docs-only route: return policy](screenshots/01_docs_only_return_policy.png)

### 2. Docs only: rental terms
A second docs-only question. The answer works out the weekend price ($35 + $18 = $53 under the Weekend Block rule), the $300 deposit and the required checkout briefing, all from document `CF-POL-002`.

![Docs-only route: rental terms](screenshots/02_docs_only_rental_terms.png)

### 3. Web only: live avalanche information
A question with no Cairnfield content. The root agent called only `field_conditions_scout`, which returned the Northwest Avalanche Center's report with its date.

![Web-only route: live avalanche information](screenshots/03_web_only_avalanche_rating.png)

### 4. Both sources: product facts from the data store
The root agent called both specialists in one turn (events 2–5). The left panel shows the response from the data store: the Ember 15 and Drift 0 comfort and limit ratings, citing Document ID `CF-SPEC-004`.

![Both routes: response from the data store](screenshots/04_both_docs_result.png)

### 5. Both sources: forecast from Google Search
The same turn. The left panel shows the response from `field_conditions_scout`: the Camp Muir forecast for December 4–6. The root agent combined the two responses into one recommendation.

![Both routes: response from Google Search](screenshots/05_both_web_result.png)

### 6. Fallback: question not covered by the documents
The documents have no price-matching policy. The data store search found nothing, and the root agent said so rather than inventing a policy.

![Fallback route](screenshots/06_fallback_not_in_docs.png)

### Observations from testing
- **Combined answer (Screenshots 04–05):** routing worked as designed, but the final recommendation compared the forecast lows with the bags' *limit* ratings. The documents' selection rule uses the *comfort* rating, with at least 10°F of margin below the low plus 5°F above 9,000 ft. The data store response included the ratings but not that rule. Under the rule, neither bag covers a low of −8°F (Drift 0 comfort: 11°F), so the answer should also have said that. A next step would be to have the docs specialist always return the selection rule alongside product specs.
- **Fallback (Screenshot 06):** the root agent correctly stopped after the documents had no answer, because a price-match question gains nothing from a web search. Its `Source:` line still read "-> Web search", which describes a search that did not run. A separate "Not in Cairnfield docs" label would make this route exact.

---

## How it works

```
cairnfield_concierge (root LlmAgent: routes, combines, labels the source)
 ├─ AgentTool(catalog_and_policy_specialist) ── VertexAiSearchTool ──► data store "cairnfield-docs" (8 docs)
 └─ AgentTool(field_conditions_scout) ───────── google_search ──────► live public web
```

| Route | When the root agent uses it | What happens |
|---|---|---|
| Docs only | Cairnfield policies, prices, products, services | `catalog_and_policy_specialist` answers with exact figures and Document IDs |
| Web only | Current conditions or public facts unrelated to Cairnfield | `field_conditions_scout` answers with dated, named sources |
| Both | Cairnfield product facts checked against real-world conditions | Both specialists are called; the root agent combines their answers |
| Fallback | The docs specialist returns `NOT_IN_CAIRNFIELD_DOCS` | The root agent says the documents do not cover it, and uses web search only if public information would help (labelled as not Cairnfield policy) |

### Design decisions
- **Each grounding tool in its own specialist, exposed as an `AgentTool`.** ADK's built-in tools (`VertexAiSearchTool`, `google_search`) are kept separate from each other. Wrapping each specialist as a tool lets the root agent call one or both in a single turn and combine the results, which `sub_agents` transfer would not allow.
- **A fixed "not found" reply.** The docs specialist answers only from retrieved documents and returns `NOT_IN_CAIRNFIELD_DOCS` when they have no answer, which gives the root agent an unambiguous signal for the fallback route.
- **Facts a model could not guess.** The synthetic documents use deliberately unusual values (a 47-day return window, a $12 sanitation fee, a 20-minute avalanche-kit briefing), so a correct answer shows that it came from retrieval.
- **Source labels on every answer.** The `Source:` line makes the route visible in each reply without opening the event trace.
- **Low temperature (0.1) on both specialists** so prices and ratings are reported exactly.

### The documents
| Document ID | Title |
|---|---|
| CF-POL-001 | Returns and exchanges policy |
| CF-POL-002 | Gear rental program terms |
| CF-POL-003 | The Cairn Guarantee (warranty and repairs) |
| CF-SPEC-004 | Sleeping bag specifications and selection guide |
| CF-SPEC-005 | Tents and shelters specifications |
| CF-POL-006 | Trail Ledger membership program |
| CF-OPS-007 | Store locations, hours and services |
| CF-POL-008 | Shipping, backorders and gift cards |

All company details, products, prices and policies are fictional.

---

## Folder layout

```
challenge-2-rag/
├── README.md                     ← you are here
├── cairnfield_concierge/
│   ├── agent.py                  ← root agent and both specialists (the Challenge 2 code)
│   └── .env.example              ← project, model and data store settings (copy to .env)
├── data/cairnfield-docs/         ← the 8 synthetic documents indexed in the data store
├── scripts/
│   ├── preflight.sh              ← checks gcloud auth, APIs, IAM and a live model call
│   ├── create_datastore.sh       ← bucket, data store, metadata import, search smoke test
│   └── _common.sh                ← shared settings for both scripts
├── screenshots/                  ← evidence 01–06 (see screenshots/README.md)
└── requirements.txt
```

## How to run

From this folder:

1. `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
2. Copy `cairnfield_concierge/.env.example` to `cairnfield_concierge/.env` and set `GOOGLE_CLOUD_PROJECT` and `CAIRNFIELD_MODEL`.
3. Sign in: `gcloud auth application-default login`, then `gcloud auth application-default set-quota-project <project-id>`.
4. `bash scripts/preflight.sh` to check access, then `bash scripts/create_datastore.sh` to build the data store (indexing takes a few minutes).
5. `adk web`, open the printed URL, choose `cairnfield_concierge`, and send the prompts above.
