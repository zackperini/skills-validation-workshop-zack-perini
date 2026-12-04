"""Shared test setup: repo on sys.path, a throwaway state DB, no real network for unit tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def store(tmp_path):
    from ads_ops.mcp_servers.backend_store import Store

    return Store(str(tmp_path / "state.db"))


class FakeOsrm:
    """Answers OSRM-shaped requests with straight lines between the requested points.

    `routes_for` lets a test add extra alternatives (lists of (lat, lon) via-points)
    for a given origin/destination pair.
    """

    def __init__(self):
        self.calls: list[str] = []
        self.extra_routes: dict[tuple, list[list[tuple[float, float]]]] = {}
        self.fail = False

    @staticmethod
    def _parse(url: str) -> tuple[str, list[tuple[float, float]]]:
        service = url.split("/")[-4]
        coords = url.rsplit("/", 1)[-1]
        pts = []
        for pair in coords.split(";"):
            lon, lat = (float(x) for x in pair.split(","))
            pts.append((lat, lon))
        return service, pts

    @staticmethod
    def _line(points: list[tuple[float, float]], n: int = 40) -> list[list[float]]:
        out = []
        for (la1, lo1), (la2, lo2) in zip(points, points[1:]):
            for i in range(n):
                t = i / n
                out.append([lo1 + t * (lo2 - lo1), la1 + t * (la2 - la1)])
        out.append([points[-1][1], points[-1][0]])
        return out

    def _route_obj(self, points, mode="driving"):
        from ads_ops.mcp_servers.routing_core import haversine_m

        dist = sum(haversine_m(*a, *b) for a, b in zip(points, points[1:]))
        return {
            "distance": dist, "duration": dist / 20.0,
            "geometry": {"coordinates": self._line(points)},
            "legs": [{"summary": "Test Highway", "steps": [{"mode": mode}]}],
        }

    def __call__(self, url: str, params: dict) -> dict:
        self.calls.append(url)
        if self.fail:
            raise ConnectionError("simulated outage")
        service, pts = self._parse(url)
        if service == "route":
            key = (round(pts[0][0], 3), round(pts[0][1], 3), round(pts[-1][0], 3), round(pts[-1][1], 3))
            routes = [self._route_obj(pts)]
            for via in self.extra_routes.get(key, []):
                routes.append(self._route_obj([pts[0], *via, pts[-1]]))
            if params.get("alternatives") == "false":
                routes = routes[:1]
            return {"code": "Ok", "routes": routes}
        if service == "table":
            from ads_ops.mcp_servers.routing_core import haversine_m

            dest = pts[-1]
            rows = [[haversine_m(*p, *dest) / 20.0] for p in pts[:-1]]
            dists = [[haversine_m(*p, *dest)] for p in pts[:-1]]
            return {"code": "Ok", "durations": rows, "distances": dists}
        if service == "nearest":
            lat, lon = pts[0]
            return {"code": "Ok", "waypoints": [{"name": "Test Road", "location": [lon, lat], "distance": 12.3}]}
        return {"code": "InvalidService"}


@pytest.fixture()
def fake_osrm():
    return FakeOsrm()


@pytest.fixture()
def router(store, fake_osrm):
    from ads_ops.mcp_servers.routing_core import OsrmClient, Router, Throttle

    client = OsrmClient(base_url="https://osrm.test", http_get=fake_osrm, throttle=Throttle(0))
    return Router(store, client)
