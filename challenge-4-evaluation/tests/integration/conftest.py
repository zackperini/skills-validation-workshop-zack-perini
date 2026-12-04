"""Live-model fixtures. Every test here is marked `integration` and is skipped
when no Google Cloud credentials are available."""

from __future__ import annotations

import uuid

import pytest


def _have_credentials() -> bool:
    try:
        import google.auth

        google.auth.default()
        return True
    except Exception:  # noqa: BLE001
        return False


def pytest_collection_modifyitems(config, items):
    has_creds = _have_credentials()
    skip = pytest.mark.skip(reason="no Google Cloud credentials (run: gcloud auth application-default login)")
    for item in items:
        if "tests/integration" in str(item.fspath).replace("\\", "/"):
            item.add_marker(pytest.mark.integration)
            if not has_creds:
                item.add_marker(skip)


class LiveChat:
    """A real ADK session with one prompt version of the agent."""

    def __init__(self, version: str):
        from google.adk.runners import InMemoryRunner

        from harvest_core.agent_factory import build_agent

        self.version = version
        self.runner = InMemoryRunner(agent=build_agent(version), app_name=f"harvest_{version}_tests")
        self.user_id = "integration-user"
        self.session_id = None

    async def send(self, text: str) -> str:
        from google.genai import types

        if self.session_id is None:
            session = await self.runner.session_service.create_session(
                app_name=self.runner.app_name, user_id=self.user_id, session_id=str(uuid.uuid4())
            )
            self.session_id = session.id
        reply = []
        async for event in self.runner.run_async(
            user_id=self.user_id,
            session_id=self.session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=text)]),
        ):
            if event.content and event.content.parts and event.is_final_response():
                reply += [p.text for p in event.content.parts if p.text and not getattr(p, "thought", False)]
        return "".join(reply).strip()


@pytest.fixture
def chat_factory():
    return LiveChat
