"""Routing for ADS: OSRM (Open Source Routing Machine) plus closure awareness.

Plain Python with no MCP or ADK imports, so it is unit-testable with a fake HTTP getter.

OSRM public server (https://router.project-osrm.org, operated by FOSSGIS):
  * no API key; usage policy: at most 1 request/second, a real User-Agent,
    no heavy use, and OpenStreetMap attribution on results.
  * this module enforces that with a throttle shared by every process on the
    machine (a lock file holding the last request time) plus an in-process cache.

Closure awareness. OSRM's public server routes on OpenStreetMap and knows
nothing about ADS closures, so this module:
  1. asks OSRM for up to 3 alternative routes,
  2. builds each closed segment's road geometry (an OSRM route between the
     segment's start and end, cached), and
  3. rejects any route that runs along a closed segment.
If every alternative uses a closed road, it says so instead of inventing a detour.

If OSRM cannot be reached, results fall back to a straight-line estimate and
are clearly marked approximate.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

ATTRIBUTION = "Routing: OSRM (project-osrm.org) on OpenStreetMap data, (c) OpenStreetMap contributors"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
LOCK_FILE = Path(tempfile.gettempdir()) / "ads_osrm_throttle.lock"
EARTH_M = 6_371_000.0
# Straight-line fallback: road distance ~1.35x crow-flies, 45 km/h average in storm conditions.
FALLBACK_ROAD_FACTOR = 1.35
FALLBACK_KMH = 45.0
CLOSURE_HIT_METERS = 80.0
CLOSURE_HIT_FRACTION = 0.4

HttpGet = Callable[[str, dict[str, Any]], dict[str, Any]]


# ------------------------------------------------------------------ geometry
def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(a))


def _project(lat: float, lon: float, lat0: float) -> tuple[float, float]:
    """Local equirectangular projection to metres (good enough at segment scale)."""
    x = math.radians(lon) * EARTH_M * math.cos(math.radians(lat0))
    y = math.radians(lat) * EARTH_M
    return x, y


def _point_segment_m(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def sample_polyline(coords: list[tuple[float, float]], every_m: float = 250.0) -> list[tuple[float, float]]:
    """Points every `every_m` metres along a (lat, lon) polyline, endpoints included."""
    if len(coords) < 2:
        return list(coords)
    out = [coords[0]]
    carry = 0.0
    for (la1, lo1), (la2, lo2) in zip(coords, coords[1:]):
        seg = haversine_m(la1, lo1, la2, lo2)
        pos = every_m - carry
        while pos < seg:
            t = pos / seg
            out.append((la1 + t * (la2 - la1), lo1 + t * (lo2 - lo1)))
            pos += every_m
        carry = (carry + seg) % every_m
    out.append(coords[-1])
    return out


def fraction_near(samples: list[tuple[float, float]], route: list[tuple[float, float]], within_m: float) -> float:
    """Share of `samples` (lat, lon) lying within `within_m` of the `route` polyline."""
    if not samples or len(route) < 2:
        return 0.0
    lat0 = samples[0][0]
    r = [_project(la, lo, lat0) for la, lo in route]
    # Bounding-box prefilter keeps this fast on long routes.
    pad = within_m * 2
    hits = 0
    for la, lo in samples:
        p = _project(la, lo, lat0)
        best = math.inf
        for a, b in zip(r, r[1:]):
            if (min(a[0], b[0]) - pad > p[0] or max(a[0], b[0]) + pad < p[0]
                    or min(a[1], b[1]) - pad > p[1] or max(a[1], b[1]) + pad < p[1]):
                continue
            best = min(best, _point_segment_m(p, a, b))
            if best <= within_m:
                break
        hits += best <= within_m
    return hits / len(samples)


# ------------------------------------------------------------------ HTTP + throttle
def _default_http_get(user_agent: str, timeout_s: float) -> HttpGet:
    import httpx

    def get(url: str, params: dict[str, Any]) -> dict[str, Any]:
        r = httpx.get(url, params=params, headers={"User-Agent": user_agent}, timeout=timeout_s)
        r.raise_for_status()
        return r.json()

    return get


class Throttle:
    """At most one request per `min_interval_s`, shared across processes via a lock file."""

    def __init__(self, min_interval_s: float, lock_file: Path = LOCK_FILE, sleep=time.sleep, clock=time.time):
        self.min_interval_s = min_interval_s
        self.lock_file = lock_file
        self.sleep, self.clock = sleep, clock

    def wait(self) -> None:
        if self.min_interval_s <= 0:
            return
        try:
            import fcntl
        except ImportError:  # pragma: no cover (Windows): in-process only
            fcntl = None
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock_file, "a+") as fh:
            if fcntl:
                fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                fh.seek(0)
                raw = fh.read().strip()
                last = float(raw) if raw else 0.0
                gap = self.min_interval_s - (self.clock() - last)
                if gap > 0:
                    self.sleep(gap)
                fh.seek(0)
                fh.truncate()
                fh.write(str(self.clock()))
                fh.flush()
            finally:
                if fcntl:
                    fcntl.flock(fh, fcntl.LOCK_UN)


class OsrmClient:
    def __init__(
        self,
        base_url: str | None = None,
        user_agent: str | None = None,
        min_interval_s: float | None = None,
        http_get: HttpGet | None = None,
        throttle: Throttle | None = None,
        timeout_s: float = 20.0,
    ):
        self.base_url = (base_url or os.getenv("OSRM_BASE_URL") or "https://router.project-osrm.org").rstrip("/")
        ua = user_agent or os.getenv("ADS_HTTP_USER_AGENT") or "ads-field-ops-prototype/1.0 (training lab)"
        interval = min_interval_s if min_interval_s is not None else float(os.getenv("OSRM_MIN_INTERVAL_S", "1.1"))
        self.http_get = http_get or _default_http_get(ua, timeout_s)
        self.throttle = throttle or Throttle(interval)
        self._cache: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _coords(points: list[tuple[float, float]]) -> str:
        return ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in points)

    def _get(self, service: str, points: list[tuple[float, float]], params: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/{service}/v1/driving/{self._coords(points)}"
        key = url + "?" + json.dumps(params, sort_keys=True)
        if key in self._cache:
            return self._cache[key]
        self.throttle.wait()
        data = self.http_get(url, params)
        if data.get("code") != "Ok":
            raise RuntimeError(f"OSRM {service} returned {data.get('code')}: {data.get('message', '')}")
        self._cache[key] = data
        return data

    def route(self, points: list[tuple[float, float]], alternatives: bool = True) -> dict[str, Any]:
        return self._get("route", points, {
            "overview": "full", "geometries": "geojson", "alternatives": "3" if alternatives else "false", "steps": "true",
        })

    def table(self, sources: list[tuple[float, float]], destination: tuple[float, float]) -> dict[str, Any]:
        pts = list(sources) + [destination]
        return self._get("table", pts, {
            "sources": ";".join(str(i) for i in range(len(sources))),
            "destinations": str(len(sources)),
            "annotations": "duration,distance",
        })

    def nearest(self, point: tuple[float, float]) -> dict[str, Any]:
        return self._get("nearest", [point], {"number": "1"})


# ------------------------------------------------------------------ router
def _summarize_route(r: dict[str, Any]) -> dict[str, Any]:
    legs = r.get("legs") or []
    modes = {s.get("mode") for leg in legs for s in leg.get("steps") or []}
    roads = ", ".join(x for x in (leg.get("summary") for leg in legs) if x)
    return {
        "distance_km": round(r["distance"] / 1000, 1),
        "distance_mi": round(r["distance"] / 1609.344, 1),
        "duration_min": round(r["duration"] / 60),
        "via_roads": roads,
        "includes_ferry": "ferry" in modes,
    }


class Router:
    """Closure-aware routing over the ADS backend state."""

    def __init__(self, store, client: OsrmClient | None = None):
        self.store = store
        self.client = client or OsrmClient()
        self._closure_geom: dict[str, list[tuple[float, float]]] = {}

    # -------------------------------------------------------------- closures
    def closed_segments(self) -> list[dict[str, Any]]:
        return [s for s in self.store._all("segment") if s["status"] == "closed"]

    def _segment_geometry(self, seg: dict[str, Any]) -> list[tuple[float, float]]:
        sid = seg["segment_id"]
        if sid not in self._closure_geom:
            a = (seg["start"]["lat"], seg["start"]["lon"])
            b = (seg["end"]["lat"], seg["end"]["lon"])
            try:
                data = self.client.route([a, b], alternatives=False)
                coords = [(lat, lon) for lon, lat in data["routes"][0]["geometry"]["coordinates"]]
            except Exception:  # noqa: BLE001 - fall back to the straight line
                coords = [a, b]
            self._closure_geom[sid] = coords
        return self._closure_geom[sid]

    def closures_on(self, route_coords: list[tuple[float, float]]) -> list[dict[str, Any]]:
        hits = []
        for seg in self.closed_segments():
            samples = sample_polyline(self._segment_geometry(seg))
            frac = fraction_near(samples, route_coords, CLOSURE_HIT_METERS)
            if frac >= CLOSURE_HIT_FRACTION:
                hits.append({"segment_id": seg["segment_id"], "name": seg["name"], "notes": seg.get("notes", "")})
        return hits

    # -------------------------------------------------------------- tools
    @staticmethod
    def _fallback(a: tuple[float, float], b: tuple[float, float], reason: str) -> dict[str, Any]:
        km = haversine_m(*a, *b) / 1000 * FALLBACK_ROAD_FACTOR
        return {
            "status": "APPROXIMATE",
            "approximate": True,
            "warning": f"OSRM routing unavailable ({reason}). Straight-line estimate only; closures were NOT checked.",
            "best_route": {"distance_km": round(km, 1), "distance_mi": round(km / 1.609344, 1),
                           "duration_min": round(km / FALLBACK_KMH * 60)},
        }

    def route(self, a: tuple[float, float], b: tuple[float, float], avoid_closures: bool = True) -> dict[str, Any]:
        base = {"from": {"lat": a[0], "lon": a[1]}, "to": {"lat": b[0], "lon": b[1]}, "attribution": ATTRIBUTION}
        try:
            data = self.client.route([a, b], alternatives=True)
        except Exception as exc:  # noqa: BLE001
            return {**base, **self._fallback(a, b, f"{type(exc).__name__}: {exc}")}
        options = []
        for idx, r in enumerate(data.get("routes") or []):
            coords = [(lat, lon) for lon, lat in r["geometry"]["coordinates"]]
            summary = _summarize_route(r)
            summary["alternative"] = idx
            summary["closed_segments_on_route"] = self.closures_on(coords) if avoid_closures else []
            options.append(summary)
        usable = [o for o in options if not o["closed_segments_on_route"] and not o["includes_ferry"]]
        if usable:
            best = usable[0]
            note = "" if best["alternative"] == 0 else "Fastest OSRM route used a closed road; this is the best open alternative."
            return {**base, "approximate": False, "status": "OK", "best_route": best, "note": note,
                    "alternatives_checked": len(options)}
        blockers = sorted({c["segment_id"] for o in options for c in o["closed_segments_on_route"]})
        ferry_only = all(o["includes_ferry"] for o in options) if options else False
        return {
            **base,
            "approximate": False,
            "status": "NO_OPEN_ROAD_ROUTE",
            "blocked_by_closures": blockers,
            "ferry_only": ferry_only,
            "alternatives_checked": len(options),
            "fastest_if_open": options[0] if options else None,
            "note": (
                "Every road route OSRM found uses a closed ADS segment"
                + (" or needs a ferry" if ferry_only else "")
                + ". Do not dispatch along it; use a unit on the other side of the closure or wait for reopening."
            ),
        }

    def eta_to_segment(self, segment_id: str, district: str = "", max_units: int = 5) -> dict[str, Any]:
        seg = self.store._get("segment", segment_id)
        if not seg:
            return {"error": f"No road segment with id '{segment_id}'."}
        target = (seg["start"]["lat"], seg["start"]["lon"])
        d = (district or seg["district"]).strip().upper()
        fleet = self.store.fleet_status(district="" if d == "ALL" else d)["plows"]
        candidates = [p for p in fleet if p["status"] in ("available", "standby")]
        if not candidates:
            return {"segment_id": seg["segment_id"], "district": d, "candidates": [],
                    "note": "No available or standby units in this district. Try district='ALL'."}
        sources = [(p["location"]["lat"], p["location"]["lon"]) for p in candidates]
        approximate, warning = False, ""
        try:
            data = self.client.table(sources, target)
            durations = [row[0] for row in data["durations"]]
            distances = [row[0] for row in (data.get("distances") or [[None]] * len(sources))]
        except Exception as exc:  # noqa: BLE001
            approximate, warning = True, f"OSRM unavailable ({type(exc).__name__}); straight-line estimates."
            distances = [haversine_m(*s, *target) * FALLBACK_ROAD_FACTOR for s in sources]
            durations = [m / 1000 / FALLBACK_KMH * 3600 for m in distances]
        ranked = []
        for p, dur, dist in zip(candidates, durations, distances):
            ranked.append({
                "plow_id": p["plow_id"], "unit_type": p["unit_type"], "status": p["status"],
                "home_depot": p["home_depot"], "eligible_for_new_assignment": p["eligible_for_new_assignment"],
                "eligibility_reasons": p["reasons"], "crew_hours_on_shift": p["crew_hours_on_shift"],
                "eta_min": None if dur is None else round(dur / 60),
                "distance_km": None if dist is None else round(dist / 1000, 1),
                "reachable_by_road": dur is not None,
            })
        ranked.sort(key=lambda x: (not x["eligible_for_new_assignment"], x["eta_min"] is None, x["eta_min"] or 0))
        out = {
            "segment_id": seg["segment_id"], "segment_name": seg["name"], "district": d,
            "segment_status": seg["status"], "candidates": ranked[: max(1, int(max_units))],
            "approximate": approximate, "attribution": ATTRIBUTION,
            "note": "ETA ignores closures; confirm the chosen unit's path with route_plow_to_segment.",
        }
        if warning:
            out["warning"] = warning
        return out

    def nearest_road(self, lat: float, lon: float) -> dict[str, Any]:
        try:
            wp = self.client.nearest((lat, lon))["waypoints"][0]
        except Exception as exc:  # noqa: BLE001
            return {"error": f"OSRM nearest unavailable: {type(exc).__name__}: {exc}"}
        lon2, lat2 = wp["location"]
        return {"road_name": wp.get("name") or "(unnamed road)", "snapped": {"lat": lat2, "lon": lon2},
                "distance_m": round(wp.get("distance", 0)), "attribution": ATTRIBUTION}


def geocode(name: str, max_results: int = 3, http_get: HttpGet | None = None) -> dict[str, Any]:
    """Place name -> coordinates (Open-Meteo, no key). Alaska matches ranked first."""
    get = http_get or _default_http_get(os.getenv("ADS_HTTP_USER_AGENT") or "ads-field-ops-prototype/1.0", 15.0)
    try:
        data = get(GEOCODE_URL, {"name": name, "count": 10, "language": "en", "format": "json", "countryCode": "US"})
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Geocoding unavailable: {type(exc).__name__}: {exc}"}
    rows = data.get("results") or []
    rows.sort(key=lambda r: r.get("admin1") != "Alaska")
    matches = [
        {"name": r.get("name"), "region": r.get("admin1"), "latitude": r.get("latitude"), "longitude": r.get("longitude")}
        for r in rows[: max(1, min(int(max_results), 10))]
    ]
    if not matches:
        return {"error": f"No place found matching '{name}'."}
    return {"source": "Open-Meteo Geocoding API", "matches": matches}
