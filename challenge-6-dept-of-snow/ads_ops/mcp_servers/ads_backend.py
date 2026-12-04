"""Custom MCP server #1: the ADS operations backend (fleet, roads, tickets, alerts).

Runs over stdio. The agent launches it with the same Python interpreter
(see ads_ops/agent_factory.py), exactly like the Challenge 3 USGS server.

Read tools answer questions. Write tools only PROPOSE a change; the change is
applied by commit_action after the operator confirms (human in the loop).

Run standalone for a quick check (it waits for MCP messages on stdin):
    python ads_ops/mcp_servers/ads_backend.py
"""

from __future__ import annotations

import os
from typing import Any

try:  # imported as part of the ads_ops package (tests)
    from .backend_store import DEFAULT_DB, Store
except ImportError:  # launched as a script by the MCP client
    from backend_store import DEFAULT_DB, Store

# mcp >= 2.0 renamed FastMCP to MCPServer; support both (Challenge 3 pattern).
try:
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

mcp = _Server("ads_backend")
_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = Store(os.getenv("ADS_STATE_DB") or DEFAULT_DB)
    return _store


# ---------------------------------------------------------------- read tools
@mcp.tool()
def get_situation_overview() -> dict[str, Any]:
    """Statewide snapshot: active storms, per-district plow counts, closed
    segments, unassigned dispatch tickets and the number of pending actions.
    Start here for broad "what's going on" questions."""
    return store().situation_overview()


@mcp.tool()
def get_active_storms(district: str = "") -> dict[str, Any]:
    """Active winter storms with forecast, expected end time and avalanche hazard.

    Args:
        district: Optional district id (ANC, MSU, KEN, FAI, VCR, JNU). Empty = all.
    """
    return store().active_storms(district)


@mcp.tool()
def list_road_segments(district: str = "", route: str = "", status: str = "", priority_tier: int = 0) -> dict[str, Any]:
    """List maintained road segments with status, surface condition, snow depth,
    priority tier (1 = highest) and when each was last plowed.

    Args:
        district: Optional district id (ANC, MSU, KEN, FAI, VCR, JNU).
        route: Optional road name words, e.g. "Glenn", "Seward Highway".
        status: Optional filter: open, chains_required, restricted or closed.
        priority_tier: Optional tier filter 1, 2 or 3 (0 = any).
    """
    return store().list_segments(district, route, status, priority_tier)


@mcp.tool()
def get_road_segment(segment: str) -> dict[str, Any]:
    """Full details for a road segment, looked up by id (e.g. SEG-SEW-04) or by
    words such as "Seward Turnagain Pass" or "Parks Willow". Includes start/end
    coordinates for routing, avalanche-zone flag and operator notes."""
    return store().find_segment(segment)


@mcp.tool()
def list_closures(district: str = "") -> dict[str, Any]:
    """Closed or restricted segments with reason, estimated reopening and the
    public alerts already issued for them.

    Args:
        district: Optional district id. Empty = statewide.
    """
    return store().list_closures(district)


@mcp.tool()
def get_fleet_status(district: str = "", status: str = "") -> dict[str, Any]:
    """Plows and other units with status, location, crew hours on shift and
    whether each is eligible for a new assignment under hours-of-service rules.

    Args:
        district: Optional district id (ANC, MSU, KEN, FAI, VCR, JNU).
        status: Optional filter: available, standby, plowing, en_route,
            refueling or out_of_service.
    """
    return store().fleet_status(district, status)


@mcp.tool()
def get_plow(plow_id: str) -> dict[str, Any]:
    """One unit by id (e.g. PL-201) with its crew and assignment eligibility."""
    return store().get_plow(plow_id)


@mcp.tool()
def list_dispatch_tickets(status: str = "", district: str = "") -> dict[str, Any]:
    """Dispatch tickets (work orders).

    Args:
        status: Optional filter: unassigned, dispatched, in_progress or done.
        district: Optional district id of the road segment.
    """
    return store().list_tickets(status, district)


@mcp.tool()
def list_public_alerts() -> dict[str, Any]:
    """Public safety alerts already published, newest last."""
    return store().list_alerts()


@mcp.tool()
def list_depots(district: str = "") -> dict[str, Any]:
    """Maintenance stations (depots) with coordinates.

    Args:
        district: Optional district id.
    """
    return store().list_depots(district)


# ---------------------------------------------------------------- propose (write, step 1)
@mcp.tool()
def propose_dispatch(plow_id: str, segment_id: str, priority: str = "P2", notes: str = "") -> dict[str, Any]:
    """PROPOSE sending a unit to a road segment. Checks hours of service, unit
    status, closures/avalanche zones, fuel and district. Returns either
    BLOCKED with the rule that stops it, or PENDING_CONFIRMATION with an
    action_id. Nothing changes until the operator confirms.

    Args:
        plow_id: Unit id, e.g. PL-201.
        segment_id: Road segment id, e.g. SEG-GLN-02.
        priority: P1 (Tier 1 / safety critical), P2 or P3.
        notes: Optional short instruction for the crew.
    """
    return store().propose_dispatch(plow_id, segment_id, priority, notes)


@mcp.tool()
def propose_road_status_change(segment_id: str, new_status: str, reason: str, estimated_reopen: str = "") -> dict[str, Any]:
    """PROPOSE opening, restricting or closing a road segment. Returns an
    action_id and the role that must approve it. Nothing changes until the
    operator confirms.

    Args:
        segment_id: Road segment id, e.g. SEG-THN-01.
        new_status: open, chains_required, restricted or closed.
        reason: Why (required), e.g. "visibility under 1/4 mile with drifting".
        estimated_reopen: Optional estimate, e.g. "14:00 AKST".
    """
    return store().propose_road_status_change(segment_id, new_status, reason, estimated_reopen)


@mcp.tool()
def propose_public_alert(
    severity: str,
    headline: str,
    sms_text: str,
    segment_ids: list[str],
    public_action: str,
    next_update: str,
    full_text: str = "",
) -> dict[str, Any]:
    """PROPOSE a public safety alert. Validates required fields, the SMS length
    limit and that no internal crew identifiers appear. Returns REJECTED with
    the problems, or PENDING_CONFIRMATION with an action_id and approver role.

    Args:
        severity: ADVISORY, WARNING or EMERGENCY.
        headline: One line: road, place, what is happening.
        sms_text: Text/SMS version, 280 characters or fewer.
        segment_ids: Affected segment ids, e.g. ["SEG-SEW-04"].
        public_action: What drivers should do, e.g. "Delay travel; use 511".
        next_update: When the next update will be issued, e.g. "11:00 AKST".
        full_text: Optional longer web/511 version.
    """
    return store().propose_public_alert(severity, headline, sms_text, segment_ids, public_action, next_update, full_text)


# ---------------------------------------------------------------- confirm (write, step 2; hub only)
@mcp.tool()
def list_pending_actions() -> dict[str, Any]:
    """Actions proposed but not yet confirmed or cancelled, newest first."""
    return store().list_actions(status="PENDING")


@mcp.tool()
def commit_action(action_id: str, confirmed_by: str = "operator") -> dict[str, Any]:
    """APPLY a pending action. Only call this when the operator's latest message
    explicitly confirms this action (for example "confirm ACT-0003").

    Args:
        action_id: The pending action id, e.g. ACT-0003.
        confirmed_by: Who confirmed it (default "operator").
    """
    return store().commit_action(action_id, confirmed_by)


@mcp.tool()
def cancel_action(action_id: str, reason: str = "") -> dict[str, Any]:
    """Cancel a pending action so it can no longer be committed."""
    return store().cancel_action(action_id, reason)


@mcp.tool()
def get_action_log(limit: int = 10) -> dict[str, Any]:
    """Recent proposed, committed and cancelled actions (audit trail)."""
    return store().list_actions(limit=max(1, min(int(limit), 50)))


if __name__ == "__main__":
    mcp.run(transport="stdio")
