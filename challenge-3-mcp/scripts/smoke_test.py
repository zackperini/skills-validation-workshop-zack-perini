"""Preflight check: connects to BOTH MCP servers and lists their tools.

Run from the project root:   python scripts/smoke_test.py
Add --live to also call one USGS tool and one BigQuery query.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


async def main(live: bool) -> int:
    from earthquake_watch import agent as a

    ok = True
    for label, toolset in [
        ("Custom USGS MCP (stdio)", a.usgs_toolset),
        ("Google BigQuery MCP (remote)", a.bigquery_toolset),
    ]:
        try:
            tools = await toolset.get_tools()
            names = sorted(t.name for t in tools)
            print(f"[OK]   {label}: {len(names)} tools -> {', '.join(names)}")
            if not names:
                ok = False
        except Exception as exc:  # noqa: BLE001
            ok = False
            print(f"[FAIL] {label}: {type(exc).__name__}: {exc}")

    if live and ok:
        from earthquake_watch.mcp_server import usgs_server as s

        res = await s.recent_earthquakes(min_magnitude=5, days=3, limit=3)
        print("[LIVE] USGS recent_earthquakes:", res.get("count", res))

        tools = {t.name: t for t in await a.bigquery_toolset.get_tools()}
        decl = tools["execute_sql_readonly"]._get_declaration()
        print("[LIVE] execute_sql_readonly params:",
              decl.parameters_json_schema or decl.parameters)

    for ts in (a.usgs_toolset, a.bigquery_toolset):
        await ts.close()
    print("\nAll good." if ok else "\nSee README > 'If something fails'.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main("--live" in sys.argv)))
