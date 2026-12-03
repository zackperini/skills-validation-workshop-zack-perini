"""Offline unit tests for the custom MCP server (no network needed)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

# Load the server file directly so tests don't need Google Cloud credentials
# (importing the earthquake_watch package would build the agents).
_SERVER = (
    Path(__file__).resolve().parents[1]
    / "earthquake_watch" / "mcp_server" / "usgs_server.py"
)
_spec = importlib.util.spec_from_file_location("usgs_server", _SERVER)
s = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s)

FEATURE = {
    "type": "Feature",
    "id": "us7000test",
    "properties": {
        "mag": 6.4,
        "magType": "mww",
        "place": "45 km E of Example, Japan",
        "time": 1764720000000,
        "updated": 1764723600000,
        "tsunami": 1,
        "alert": "yellow",
        "felt": 120,
        "cdi": 5.1,
        "mmi": 6.2,
        "sig": 700,
        "status": "reviewed",
        "title": "M 6.4 - 45 km E of Example, Japan",
        "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us7000test",
    },
    "geometry": {"type": "Point", "coordinates": [142.1, 38.2, 30.5]},
}


@pytest.fixture
def calls(monkeypatch):
    seen: list[tuple[str, dict]] = []

    async def fake_get_json(url, params):
        seen.append((url, params))
        if "geocoding" in url:
            return {"results": [{"name": "Tokyo", "admin1": "Tokyo",
                                 "country": "Japan", "latitude": 35.69,
                                 "longitude": 139.69}]}
        if "eventid" in params:
            return FEATURE
        return {"features": [FEATURE]}

    monkeypatch.setattr(s, "_get_json", fake_get_json)
    return seen


async def test_recent_earthquakes_shape_and_params(calls):
    out = await s.recent_earthquakes(min_magnitude=5, days=99, limit=500)
    assert out["count"] == 1
    ev = out["events"][0]
    assert ev["event_id"] == "us7000test"
    assert (ev["latitude"], ev["longitude"], ev["depth_km"]) == (38.2, 142.1, 30.5)
    assert ev["tsunami_flag"] is True
    assert ev["time_utc"].startswith("2025-12-03")
    params = calls[0][1]
    assert params["format"] == "geojson" and params["limit"] == 50  # clamped


async def test_earthquakes_near_validates_and_passes_radius(calls):
    bad = await s.earthquakes_near(latitude=200, longitude=0)
    assert "error" in bad and not calls
    out = await s.earthquakes_near(latitude=35.7, longitude=139.7, radius_km=9999)
    assert calls[0][1]["maxradiuskm"] == 5000
    assert out["search"]["center"] == [35.7, 139.7]


async def test_details_and_geocode(calls):
    det = await s.earthquake_details("us7000test")
    assert det["estimated_intensity_mmi"] == 6.2 and det["pager_alert"] == "yellow"
    geo = await s.geocode_place("Tokyo")
    assert geo["matches"][0]["latitude"] == 35.69


async def test_network_error_is_reported_not_raised(monkeypatch):
    import httpx

    async def boom(url, params):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(s, "_get_json", boom)
    out = await s.recent_earthquakes()
    assert "error" in out
