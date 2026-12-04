"""Builds the Harvest Crate support agent for a given prompt version.

Both agent packages (harvest_agent_v1, harvest_agent_v2) call build_agent(), so
the only difference between them is the instruction file. That keeps the
before/after comparison about the instructions and nothing else.
"""

from __future__ import annotations

from pathlib import Path

from .config import Settings, http_retry_options
from .policies import load_policy_book

PROMPT_DIR = Path(__file__).with_name("prompts")
PLACEHOLDER = "[[POLICIES]]"

PROMPT_FILES = {
    "v1": "v1_baseline.md",
    "v2": "v2_revised.md",
}

AGENT_DESCRIPTIONS = {
    "v1": "Harvest Crate support agent with the baseline (simple) instructions.",
    "v2": "Harvest Crate support agent with the revised (explicit) instructions.",
}


def prompt_template(version: str) -> str:
    if version not in PROMPT_FILES:
        raise ValueError(f"Unknown prompt version {version!r}; use one of {sorted(PROMPT_FILES)}")
    return (PROMPT_DIR / PROMPT_FILES[version]).read_text(encoding="utf-8")


def build_instruction(version: str) -> str:
    template = prompt_template(version)
    if template.count(PLACEHOLDER) != 1:
        raise ValueError(f"Prompt {version} must contain {PLACEHOLDER} exactly once")
    instruction = template.replace(PLACEHOLDER, load_policy_book().render())
    # ADK replaces {name} in instructions with session state; a stray brace
    # would raise at run time, so refuse it here.
    if "{" in instruction or "}" in instruction:
        raise ValueError("Instruction text must not contain curly braces")
    return instruction


def build_agent(version: str, settings: Settings | None = None):
    from google.adk.agents import Agent
    from google.adk.models import Gemini
    from google.genai import types

    s = settings or Settings.from_env()
    return Agent(
        name=f"harvest_agent_{version}",
        description=AGENT_DESCRIPTIONS[version],
        model=Gemini(model=s.agent_model, retry_options=http_retry_options(s)),
        instruction=build_instruction(version),
        generate_content_config=types.GenerateContentConfig(temperature=0.2),
    )
