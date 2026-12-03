"""Custom MCP server: live earthquake data from the USGS (no API key needed).

Exposes plain Python functions as MCP tools over stdio:
  - geocode_place          place name -> latitude/longitude (Open-Meteo geocoding)
  - recent_earthquakes     worldwide quakes in the last N days above a magnitude
  - earthquakes_near       quakes within a radius of a point
  - earthquake_details     full details for one USGS event id

Run standalone for a quick check:
    python earthquake_watch/mcp_server/usgs_server.py
(it will sit waiting for MCP messages on stdin; Ctrl+C to stop).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

# mcp >= 2.0 renamed FastMCP to MCPServer; support both.
try:
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

USGS_QUERY_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
USER_AGENT = os.getenv(
    "USGS_USER_AGENT", "challenge-3-mcp-earthquake-watch/1.0 (training lab)"
)
TIMEOUT_S = 20.0
MAX_LIMIT = 50

mcp = _Server("usgs_earthquake_mcp")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
async def _get_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET a JSON document. Kept as one function so tests can replace it."""
    async with httpx.AsyncClient(
        timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT}
    ) as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()


def _iso_utc(epoch_ms: int | None) -> str | None:
    if epoch_ms is None:
        return None
    return datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc).isoformat()


def _start_time(days: float) -> str:
    start = datetime.now(timezone.utc) - timedelta(days=days)
    return start.strftime("%Y-%m-%dT%H:%M:%S")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _summarize_feature(feature: dict[str, Any]) -> dict[str, Any]:
    """Reduce a USGS GeoJSON feature to the fields an agent needs."""
    props = feature.get("properties", {}) or {}
    coords = (feature.get("geometry", {}) or {}).get("coordinates", [None, None, None])
    lon, lat, depth = (list(coords) + [None, None, None])[:3]
    return {
        "event_id": feature.get("id"),
        "magnitude": props.get("mag"),
        "magnitude_type": props.get("magType"),
        "place": props.get("place"),
        "time_utc": _iso_utc(props.get("time")),
        "latitude": lat,
        "longitude": lon,
        "depth_km": depth,
        "tsunami_flag": bool(props.get("tsunami")),
        "pager_alert": props.get("alert"),  # green/yellow/orange/red or None
        "felt_reports": props.get("felt"),
        "url": props.get("url"),
    }


def _error(message: str, exc: Exception | None = None) -> dict[str, Any]:
    detail = f"{message}: {exc}" if exc else message
    return {"error": detail}


async def _query_events(params: dict[str, Any]) -> dict[str, Any]:
    base = {"format": "geojson", "orderby": "time"}
    try:
        data = await _get_json(USGS_QUERY_URL, {**base, **params})
    except httpx.HTTPStatusError as exc:
        return _error("USGS returned an error", exc)
    except httpx.HTTPError as exc:
        return _error("Could not reach the USGS API", exc)

    features = data.get("features", []) or []
    events = [_summarize_feature(f) for f in features]
    return {
        "source": "USGS Earthquake Hazards Program (earthquake.usgs.gov)",
        "count": len(events),
        "events": events,
    }


# --------------------------------------------------------------------------
# MCP tools
# --------------------------------------------------------------------------
@mcp.tool()
async def geocode_place(name: str, max_results: int = 3) -> dict[str, Any]:
    """Look up the latitude and longitude of a city or place by name.

    Use this before earthquakes_near when the user gives a place name instead
    of coordinates. Works best with city or town names (e.g. "Anchorage",
    "Tokyo", "Lima"). For a whole country, pick its capital or a major city.

    Args:
        name: Place name to search for.
        max_results: How many candidate matches to return (1-10).

    Returns:
        A list of matches with name, region, country, latitude and longitude.
    """
    params = {
        "name": name,
        "count": int(_clamp(max_results, 1, 10)),
        "language": "en",
        "format": "json",
    }
    try:
        data = await _get_json(GEOCODE_URL, params)
    except httpx.HTTPError as exc:
        return _error("Could not reach the geocoding service", exc)

    results = [
        {
            "name": r.get("name"),
            "region": r.get("admin1"),
            "country": r.get("country"),
            "latitude": r.get("latitude"),
            "longitude": r.get("longitude"),
        }
        for r in data.get("results", []) or []
    ]
    if not results:
        return _error(f"No place found matching '{name}'")
    return {"source": "Open-Meteo Geocoding API", "matches": results}


@mcp.tool()
async def recent_earthquakes(
    min_magnitude: float = 4.5, days: float = 7, limit: int = 20
) -> dict[str, Any]:
    """List the most recent earthquakes worldwide.

    Args:
        min_magnitude: Only include quakes at or above this magnitude (default 4.5).
        days: How many days back to look (default 7, max 30).
        limit: Maximum number of events to return, newest first (max 50).

    Returns:
        Event list with magnitude, place, UTC time, coordinates, depth,
        tsunami flag, PAGER alert level and USGS event id.
    """
    return await _query_events(
        {
            "starttime": _start_time(_clamp(days, 0.01, 30)),
            "minmagnitude": _clamp(min_magnitude, 0, 10),
            "limit": int(_clamp(limit, 1, MAX_LIMIT)),
        }
    )


@mcp.tool()
async def earthquakes_near(
    latitude: float,
    longitude: float,
    radius_km: float = 300,
    days: float = 30,
    min_magnitude: float = 2.5,
    limit: int = 20,
) -> dict[str, Any]:
    """List recent earthquakes within a radius of a latitude/longitude point.

    Args:
        latitude: Center latitude in decimal degrees (-90 to 90).
        longitude: Center longitude in decimal degrees (-180 to 180).
        radius_km: Search radius in kilometers (default 300, max 5000).
        days: How many days back to look (default 30, max 365).
        min_magnitude: Minimum magnitude to include (default 2.5).
        limit: Maximum number of events to return, newest first (max 50).

    Returns:
        Event list in the same shape as recent_earthquakes.
    """
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return _error("latitude must be -90..90 and longitude -180..180")
    result = await _query_events(
        {
            "latitude": latitude,
            "longitude": longitude,
            "maxradiuskm": _clamp(radius_km, 1, 5000),
            "starttime": _start_time(_clamp(days, 0.01, 365)),
            "minmagnitude": _clamp(min_magnitude, 0, 10),
            "limit": int(_clamp(limit, 1, MAX_LIMIT)),
        }
    )
    if "error" not in result:
        result["search"] = {
            "center": [latitude, longitude],
            "radius_km": radius_km,
            "days": days,
        }
    return result


@mcp.tool()
async def earthquake_details(event_id: str) -> dict[str, Any]:
    """Get detailed information for a single earthquake by its USGS event id.

    Args:
        event_id: USGS event id, e.g. "us7000abcd" (from the other tools).

    Returns:
        Magnitude, location, time, depth, felt reports, community intensity
        (CDI), estimated shaking intensity (MMI), PAGER alert, tsunami flag,
        significance score and a link to the USGS event page.
    """
    try:
        feature = await _get_json(
            USGS_QUERY_URL, {"eventid": event_id, "format": "geojson"}
        )
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return _error(f"No USGS event with id '{event_id}'")
        return _error("USGS returned an error", exc)
    except httpx.HTTPError as exc:
        return _error("Could not reach the USGS API", exc)

    summary = _summarize_feature(feature)
    props = feature.get("properties", {}) or {}
    summary.update(
        {
            "title": props.get("title"),
            "status": props.get("status"),  # automatic / reviewed
            "significance": props.get("sig"),
            "community_intensity_cdi": props.get("cdi"),
            "estimated_intensity_mmi": props.get("mmi"),
            "updated_utc": _iso_utc(props.get("updated")),
            "source": "USGS Earthquake Hazards Program (earthquake.usgs.gov)",
        }
    )
    return summary


if __name__ == "__main__":
    mcp.run(transport="stdio")
