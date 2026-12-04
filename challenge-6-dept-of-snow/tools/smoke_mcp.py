"""Calls both MCP servers over stdio, exactly as the agents do, with no model.

  python -m tools.smoke_mcp               backend reads + live OSRM checks
  python -m tools.smoke_mcp --audit-seed  also snaps every seed segment endpoint to
                                          the nearest road (about 80 s at 1 request/s)

Uses its own state file (.state/smoke.db), reset first.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from tools.common import REPO_ROOT

OK, WARN, FAIL = "OK  ", "WARN", "FAIL"


def _payload(result):
    """McpTool results arrive as a dict with content/structuredContent; return the tool's dict."""
    if isinstance(result, dict):
        if isinstance(result.get("structuredContent"), dict):
            sc = result["structuredContent"]
            return sc.get("result", sc)
        for part in result.get("content") or []:
            text = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
            if text:
                try:
                    return json.loads(text)
                except ValueError:
                    return {"text": text}
    return result


async def run(audit: bool) -> int:
    os.environ["ADS_STATE_DB"] = str(REPO_ROOT / ".state" / "smoke.db")
    from ads_ops.agent_factory import backend_tools, routing_tools
    from ads_ops.config import Settings
    from ads_ops.mcp_servers.backend_store import SEED_PATH, Store

    Store(os.environ["ADS_STATE_DB"]).reset()
    s = Settings.from_env()
    backend = backend_tools(["get_situation_overview", "get_road_segment"], s)
    routing = routing_tools(["rank_units_by_eta", "route_plow_to_segment", "geocode_place", "nearest_road"], s)
    failures = 0
    try:
        b = {t.name: t for t in await backend.get_tools()}
        r = {t.name: t for t in await routing.get_tools()}
        print(f"{OK} ads_backend tools: {', '.join(sorted(b))}")
        print(f"{OK} ads_routing tools: {', '.join(sorted(r))}")

        async def call(tools, tool_name, **args):
            return _payload(await tools[tool_name].run_async(args=args, tool_context=None))

        ov = await call(b, "get_situation_overview")
        closed = {d: v["closed_segments"] for d, v in ov["districts"].items() if v["closed_segments"]}
        print(f"{OK} backend overview as of {ov['as_of']}: closures {closed}")

        eta = await call(r, "rank_units_by_eta", segment_id="SEG-PRK-04")
        top = [(c["plow_id"], c["eta_min"], c["eligible_for_new_assignment"]) for c in eta["candidates"][:3]]
        flag = WARN if eta.get("approximate") else OK
        print(f"{flag} OSRM ETA ranking to Broad Pass (SEG-PRK-04): {top}" + ("  <- straight-line fallback, OSRM unreachable" if eta.get("approximate") else ""))
        failures += flag != OK

        ok_route = await call(r, "route_plow_to_segment", plow_id="PL-201", segment_id="SEG-GLN-02")
        best = ok_route.get("best_route", {})
        flag = OK if ok_route.get("status") == "OK" and not ok_route.get("approximate") else WARN
        print(f"{flag} PL-201 -> SEG-GLN-02: {ok_route.get('status')} {best.get('distance_mi')} mi, {best.get('duration_min')} min via {best.get('via_roads')}")
        failures += flag != OK

        blocked = await call(r, "route_plow_to_segment", plow_id="PL-106", segment_id="SEG-SEW-06")
        flag = OK if blocked.get("status") == "NO_OPEN_ROAD_ROUTE" else WARN
        print(f"{flag} PL-106 (Anchorage) -> SEG-SEW-06 (Seward): {blocked.get('status')} blocked_by={blocked.get('blocked_by_closures')}"
              + ("" if flag == OK else "  <- expected the Turnagain Pass closure to block this route"))
        failures += flag != OK

        geo = await call(r, "geocode_place", name="Girdwood")
        m = (geo.get("matches") or [{}])[0]
        flag = OK if m.get("region") == "Alaska" else WARN
        print(f"{flag} geocode Girdwood: {m.get('name')}, {m.get('region')} ({m.get('latitude')}, {m.get('longitude')})")
        failures += flag != OK

        if audit:
            seed = json.loads(SEED_PATH.read_text())
            print("\nSeed audit: distance from each segment endpoint to the nearest road (OSRM nearest)")
            for seg in seed["segments"]:
                for end in ("start", "end"):
                    p = seg[end]
                    n = await call(r, "nearest_road", lat=p["lat"], lon=p["lon"])
                    dist = n.get("distance_m", -1)
                    flag = OK if 0 <= dist <= 300 else WARN
                    print(f"  {flag} {seg['segment_id']:<11} {end:<5} {dist:>6} m  {n.get('road_name', n.get('error'))}")
    finally:
        await backend.close()
        await routing.close()
    print("\nAll checks passed." if not failures else f"\n{failures} check(s) need attention (see WARN lines).")
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audit-seed", action="store_true")
    args = ap.parse_args(argv)
    return asyncio.run(run(args.audit_seed))


if __name__ == "__main__":
    sys.exit(main())
