"""Custom MCP server #2: maps and routing for ADS, built on OSRM (no API key).

Runs over stdio. Tools:
  geocode_place           place name -> coordinates (Open-Meteo geocoding)
  route_between_points    closure-aware driving route between two coordinates
  route_plow_to_segment   closure-aware route from a unit's position to a road segment
  rank_units_by_eta       available units ranked by OSRM drive time to a segment
  nearest_road            snap a coordinate to the nearest road (OSRM nearest)

It reads ADS closures and unit positions from the same state file as the
ads_backend server, so routes always respect the current closures.
"""

from __future__ import annotations

import os
from typing import Any

try:
    from .backend_store import DEFAULT_DB, Store
    from .routing_core import Router, geocode
except ImportError:  # launched as a script by the MCP client
    from backend_store import DEFAULT_DB, Store
    from routing_core import Router, geocode

try:
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

mcp = _Server("ads_routing")
_router: Router | None = None


def router() -> Router:
    global _router
    if _router is None:
        _router = Router(Store(os.getenv("ADS_STATE_DB") or DEFAULT_DB))
    return _router


def _valid(lat: float, lon: float) -> bool:
    return -90 <= lat <= 90 and -180 <= lon <= 180


@mcp.tool()
def geocode_place(name: str, max_results: int = 3) -> dict[str, Any]:
    """Coordinates for a town or place name (Alaska matches first), e.g.
    "Girdwood", "Talkeetna", "Delta Junction".

    Args:
        name: Place name.
        max_results: Number of candidate matches (1-10).
    """
    return geocode(name, max_results)


@mcp.tool()
def route_between_points(from_lat: float, from_lon: float, to_lat: float, to_lon: float, avoid_closures: bool = True) -> dict[str, Any]:
    """Driving route between two coordinates using OSRM. Checks up to 3
    alternatives against current ADS closures and returns the best open route,
    or NO_OPEN_ROAD_ROUTE with the closed segments that block every option.

    Args:
        from_lat: Start latitude.
        from_lon: Start longitude.
        to_lat: Destination latitude.
        to_lon: Destination longitude.
        avoid_closures: Reject routes that use a closed ADS segment (default true).
    """
    if not (_valid(from_lat, from_lon) and _valid(to_lat, to_lon)):
        return {"error": "Latitude must be -90..90 and longitude -180..180."}
    return router().route((from_lat, from_lon), (to_lat, to_lon), avoid_closures)


@mcp.tool()
def route_plow_to_segment(plow_id: str, segment_id: str) -> dict[str, Any]:
    """Closure-aware driving route from a unit's current position to the start
    of a road segment (distance, drive time, roads used, closures in the way).

    Args:
        plow_id: Unit id, e.g. PL-201.
        segment_id: Road segment id, e.g. SEG-GLN-02.
    """
    r = router()
    plow = r.store._get("plow", plow_id)
    seg = r.store._get("segment", segment_id)
    if not plow:
        return {"error": f"No plow with id '{plow_id}'."}
    if not seg:
        return {"error": f"No road segment with id '{segment_id}'."}
    result = r.route((plow["location"]["lat"], plow["location"]["lon"]), (seg["start"]["lat"], seg["start"]["lon"]))
    result.update(plow_id=plow["plow_id"], segment_id=seg["segment_id"], segment_name=seg["name"])
    return result


@mcp.tool()
def rank_units_by_eta(segment_id: str, district: str = "", max_units: int = 5) -> dict[str, Any]:
    """Rank available/standby units by OSRM drive time to a road segment.
    Units that fail hours-of-service rules are listed last and flagged.

    Args:
        segment_id: Road segment id, e.g. SEG-PRK-04.
        district: District to draw units from (default: the segment's district;
            "ALL" = statewide).
        max_units: How many units to return (default 5).
    """
    return router().eta_to_segment(segment_id, district, max_units)


@mcp.tool()
def nearest_road(lat: float, lon: float) -> dict[str, Any]:
    """Snap a coordinate (e.g. a crash report) to the nearest road with OSRM."""
    if not _valid(lat, lon):
        return {"error": "Latitude must be -90..90 and longitude -180..180."}
    return router().nearest_road(lat, lon)


if __name__ == "__main__":
    mcp.run(transport="stdio")
