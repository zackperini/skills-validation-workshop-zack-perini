"""Snaps seed coordinates that are off the road onto the real highway, using OSRM.

  python -m tools.fix_seed_coords            preview (no changes)
  python -m tools.fix_seed_coords --apply    write ads_ops/data/seed.json (a .bak copy is kept)

For each point flagged by `scripts/07_smoke_test_mcp.sh --audit-seed`, it asks
OSRM for the route between two nearby endpoints that ARE on the same highway
(anchors), then moves the point to the nearest vertex of that route. Every
segment endpoint that shared the old coordinate is updated, so neighbouring
segments stay connected. Afterwards re-run the audit to confirm.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys

from tools.common import REPO_ROOT

SEED = REPO_ROOT / "ads_ops" / "data" / "seed.json"

# (label, segment endpoint to fix, anchor A, anchor B): anchors are endpoints on the same highway.
FIXES = [
    ("Ingram Creek / Portage (Seward Hwy)", ("SEG-SEW-03", "end"), ("SEG-SEW-03", "start"), ("SEG-SEW-04", "end")),
    ("Talkeetna Spur junction (Parks Hwy)", ("SEG-PRK-03", "end"), ("SEG-PRK-01", "end"), ("SEG-PRK-04", "end")),
    ("Keystone Canyon (Richardson Hwy)", ("SEG-VDZ-01", "end"), ("SEG-VDZ-01", "start"), ("SEG-RIC-07", "end")),
    ("Hatcher Pass Gold Mint (Hatcher Pass Rd)", ("SEG-HAT-01", "start"), ("SEG-PAL-01", "start"), ("SEG-HAT-01", "end")),
]


def _point(segments: dict, ref: tuple[str, str]) -> tuple[float, float]:
    p = segments[ref[0]][ref[1]]
    return p["lat"], p["lon"]


def plan(seed: dict, client) -> list[dict]:
    from ads_ops.mcp_servers.routing_core import haversine_m

    segments = {s["segment_id"]: s for s in seed["segments"]}
    out = []
    for label, target, a_ref, b_ref in FIXES:
        old = _point(segments, target)
        a, b = _point(segments, a_ref), _point(segments, b_ref)
        data = client.route([a, b], alternatives=False)
        coords = [(lat, lon) for lon, lat in data["routes"][0]["geometry"]["coordinates"]]
        new = min(coords, key=lambda c: haversine_m(*old, *c))
        out.append({
            "label": label, "old": old, "new": (round(new[0], 5), round(new[1], 5)),
            "moved_m": round(haversine_m(*old, *new)),
            "via": ", ".join(leg.get("summary", "") for leg in data["routes"][0].get("legs", [])),
        })
    return out


def apply(seed: dict, changes: list[dict]) -> int:
    n = 0
    for ch in changes:
        for seg in seed["segments"]:
            for end in ("start", "end"):
                p = seg[end]
                if (round(p["lat"], 4), round(p["lon"], 4)) == (round(ch["old"][0], 4), round(ch["old"][1], 4)):
                    p["lat"], p["lon"] = ch["new"]
                    n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    from ads_ops.mcp_servers.routing_core import OsrmClient

    seed = json.loads(SEED.read_text())
    changes = plan(seed, OsrmClient())
    for ch in changes:
        print(f"{ch['label']:<42} {ch['old']} -> {ch['new']}  moved {ch['moved_m']} m  (route via {ch['via']})")
    if not args.apply:
        print("\nPreview only. Re-run with --apply to update ads_ops/data/seed.json.")
        return 0
    shutil.copy(SEED, SEED.with_suffix(".json.bak"))
    n = apply(seed, changes)
    SEED.write_text(json.dumps(seed, indent=2) + "\n")
    print(f"\nUpdated {n} segment endpoints (backup: seed.json.bak). Now run:")
    print("  bash scripts/08_reset_state.sh && bash scripts/07_smoke_test_mcp.sh --audit-seed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
