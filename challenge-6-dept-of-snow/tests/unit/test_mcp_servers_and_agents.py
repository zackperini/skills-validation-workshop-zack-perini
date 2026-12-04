"""The MCP servers start over stdio through ADK's McpToolset, and the agent tree is wired correctly.

No model calls: this only lists and calls MCP tools and inspects the agents.
"""

from __future__ import annotations

import asyncio
import re

import pytest

from ads_ops.agent_factory import (
    AGENT_FILES,
    BACKEND_READ,
    HUB_BACKEND_TOOLS,
    backend_tools,
    build_root_agent,
    load_instruction,
    routing_tools,
)
from ads_ops.config import Settings


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("ADS_STATE_DB", str(tmp_path / "mcp.db"))
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    return Settings.from_env()


async def _list_and_call(toolset, call_name, call_args):
    try:
        tools = await toolset.get_tools()
        names = sorted(t.name for t in tools)
        tool = next(t for t in tools if t.name == call_name)
        result = await tool.run_async(args=call_args, tool_context=None)
        return names, result
    finally:
        await toolset.close()


def test_backend_server_over_stdio(settings):
    ts = backend_tools(BACKEND_READ + ["propose_dispatch"], settings)
    names, result = asyncio.run(_list_and_call(ts, "get_road_segment", {"segment": "Turnagain Pass"}))
    assert names == sorted(BACKEND_READ + ["propose_dispatch"])
    text = str(result)
    assert "SEG-SEW-04" in text and "commit_action" not in names


def test_routing_server_over_stdio(settings):
    ts = routing_tools(["rank_units_by_eta", "route_plow_to_segment", "nearest_road", "geocode_place"], settings)
    names, _ = asyncio.run(_list_and_call(ts, "nearest_road", {"lat": 200, "lon": 0}))
    assert names == sorted(["rank_units_by_eta", "route_plow_to_segment", "nearest_road", "geocode_place"])


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_agent_tree(version, settings):
    root = build_root_agent(version=version, settings=settings)
    agent_tools = [t for t in root.tools if hasattr(t, "agent")]
    assert [t.agent.name for t in agent_tools] == [
        "road_status_agent", "field_dispatch_agent", "public_comms_agent", "policy_agent", "conditions_agent",
    ]
    assert root.before_tool_callback is not None
    hub_mcp = [t for t in root.tools if not hasattr(t, "agent")][0]
    assert sorted(hub_mcp.tool_filter) == sorted(HUB_BACKEND_TOOLS)
    # Spokes can never commit.
    for t in agent_tools:
        for sub in t.agent.tools:
            assert "commit_action" not in (getattr(sub, "tool_filter", None) or [])
    # Built-in grounding tools are isolated in their own agents.
    kinds = {t.agent.name: [type(x).__name__ for x in t.agent.tools] for t in agent_tools}
    assert kinds["policy_agent"] == ["VertexAiSearchTool"]
    assert kinds["conditions_agent"] == ["GoogleSearchTool"]


def test_prompts_versions_differ_and_are_valid():
    for name in AGENT_FILES:
        v1, v2 = load_instruction("v1", name), load_instruction("v2", name)
        assert v1.strip() and v2.strip() and v1 != v2
        assert len(v2) > len(v1)
    hub = load_instruction("v2", "hub")
    for needle in ("confirm ACT-xxxx", "Sources:", "road_status_agent", "conditions_agent", "ADS-SOP-002"):
        assert needle in hub
    assert re.findall(r"\{[^{}]*\}", load_instruction("v2", "comms")) == [
        "{road_status_brief?}", "{conditions_brief?}", "{policy_brief?}",
    ]
