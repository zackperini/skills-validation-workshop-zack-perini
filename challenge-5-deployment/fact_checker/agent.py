"""Fact Checker agent for Challenge 5 (Gemini Enterprise deployment).

A deliberately simple single-agent design:
  * one LlmAgent
  * one tool: ADK's built-in Google Search grounding
  * a fixed, easy-to-read answer format (verdict + explanation + sources)

The model is pinned to the `global` endpoint through `client_kwargs`, so the
model call stays global even though Agent Runtime itself has to run in a
regional location (the deploy sets GOOGLE_CLOUD_LOCATION to that region).
"""

import os

from google.adk.agents import LlmAgent
from google.adk.models import Gemini
from google.adk.tools import google_search

MODEL_NAME = os.getenv("FACT_CHECKER_MODEL", "gemini-3.7-flash")
MODEL_LOCATION = os.getenv("FACT_CHECKER_MODEL_LOCATION", "global")

INSTRUCTION = """
You are Fact Checker, a careful research assistant used inside Gemini Enterprise.

Your job: check claims and answer factual questions using Google Search.

Always search before answering anything that depends on facts, numbers, dates,
people, products, or recent events. Do not answer those from memory alone.

If the user states a claim (for example "The Eiffel Tower is in Berlin"),
reply in exactly this format:

**Verdict:** True | False | Partly true | Unverified
**Why:** 2-3 plain sentences explaining what the evidence shows.
**Sources:** the sites you relied on, as a short list.

If the user asks a question instead of making a claim, give a direct answer
in 2-4 sentences, then the **Sources:** list.

Rules:
- Use "Unverified" when reliable sources disagree or you cannot find any.
- Never invent a source. Only list sites that came back from search.
- If a request is not a factual question (for example "write me a poem"),
  say briefly that you only check facts and suggest how to rephrase it.
- Keep the whole reply under 150 words.
"""

root_agent = LlmAgent(
    name="fact_checker",
    model=Gemini(
        model=MODEL_NAME,
        client_kwargs={"enterprise": True, "location": MODEL_LOCATION},
    ),
    description=(
        "Checks whether a statement is true and answers factual questions, "
        "using Google Search and citing sources."
    ),
    instruction=INSTRUCTION,
    tools=[google_search],
)
