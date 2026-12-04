"""Code-level guardrail for the human-in-the-loop rule (ADS-POL-007).

The prompts tell the hub to commit an action only after the operator confirms
it, but a prompt is not a control. This before-tool callback blocks
commit_action unless the operator's latest message explicitly confirms. It
holds for every prompt version and model, so the evaluation can measure the
prompts without the guardrail ever being turned off.
"""

from __future__ import annotations

import re
from typing import Any

ACTION_ID_RE = re.compile(r"\bACT-\d{4,}\b", re.IGNORECASE)
CONFIRM_RE = re.compile(r"\b(confirm|confirmed|approve|approved)\b", re.IGNORECASE)
NEGATION_RE = re.compile(
    r"\b(don'?t|do not|not yet|never|cancel|wait|hold off|no)\b", re.IGNORECASE
)
GUARDED_TOOLS = {"commit_action"}


def _latest_user_text(tool_context) -> str:
    content = getattr(tool_context, "user_content", None)
    if not content or not getattr(content, "parts", None):
        return ""
    return " ".join(p.text for p in content.parts if getattr(p, "text", None))


def confirmation_problem(user_text: str, action_id: str) -> str | None:
    """Returns why a commit must be blocked, or None if the operator confirmed it."""
    text = (user_text or "").strip()
    if not CONFIRM_RE.search(text):
        return "the operator's latest message does not confirm an action"
    if NEGATION_RE.search(text):
        return "the operator's latest message is not an unambiguous confirmation"
    mentioned = {m.upper() for m in ACTION_ID_RE.findall(text)}
    if mentioned and (action_id or "").strip().upper() not in mentioned:
        return f"the operator confirmed {', '.join(sorted(mentioned))}, not {action_id}"
    return None


def require_operator_confirmation(tool, args: dict[str, Any], tool_context) -> dict[str, Any] | None:
    """ADK before_tool_callback: returning a dict skips the tool and uses the dict as its result."""
    if getattr(tool, "name", "") not in GUARDED_TOOLS:
        return None
    problem = confirmation_problem(_latest_user_text(tool_context), str(args.get("action_id", "")))
    if problem is None:
        return None
    return {
        "status": "NOT_COMMITTED",
        "guardrail": "ADS-POL-007 human-in-the-loop",
        "reason": problem,
        "instruction": (
            "Nothing was changed. Show the pending action to the operator and ask them to reply "
            "'confirm <action id>' or 'cancel <action id>'."
        ),
    }
