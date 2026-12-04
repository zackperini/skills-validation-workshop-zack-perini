"""Sends test questions to the deployed agent on Agent Runtime and prints the replies.

  python -m tools.query_deployed <resource> ["question" ...]

With no questions, runs a short smoke conversation that touches the backend MCP
server, OSRM routing, RAG and the confirmation step.
"""

from __future__ import annotations

import sys

import tools.common  # noqa: F401

DEFAULT_QUESTIONS = [
    "Which roads are closed right now?",
    "Which unit should I send to the unassigned Broad Pass ticket? Just recommend one.",
    "What is the hours-of-service limit for plow operators?",
]


def _texts(event) -> list[str]:
    content = event.get("content") if isinstance(event, dict) else getattr(event, "content", None)
    parts = (content or {}).get("parts", []) if isinstance(content, dict) else getattr(content, "parts", []) or []
    out = []
    for p in parts:
        text = p.get("text") if isinstance(p, dict) else getattr(p, "text", None)
        if text:
            out.append(text)
        call = p.get("function_call") if isinstance(p, dict) else getattr(p, "function_call", None)
        if call:
            name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
            out.append(f"[tool call: {name}]")
    return out


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(__doc__)
        return 2
    resource, questions = argv[0], argv[1:] or DEFAULT_QUESTIONS
    location = resource.split("/")[3]
    project = resource.split("/")[1]
    import vertexai
    from vertexai import agent_engines

    vertexai.init(project=project, location=location)
    remote = agent_engines.get(resource)
    session = remote.create_session(user_id="smoke-test")
    session_id = session["id"] if isinstance(session, dict) else getattr(session, "id")
    for q in questions:
        print(f"\n>>> {q}")
        for event in remote.stream_query(user_id="smoke-test", session_id=session_id, message=q):
            for t in _texts(event):
                print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
