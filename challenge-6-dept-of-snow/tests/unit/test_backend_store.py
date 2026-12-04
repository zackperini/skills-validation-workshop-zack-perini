"""ADS backend rules and the propose -> confirm -> commit flow."""

from __future__ import annotations

import json
from pathlib import Path

from ads_ops.mcp_servers.backend_store import SEED_PATH, Store

SEED = json.loads(Path(SEED_PATH).read_text())


def test_seed_integrity():
    seg_ids = {s["segment_id"] for s in SEED["segments"]}
    depot_ids = {d["depot_id"] for d in SEED["depots"]}
    districts = {d["district_id"] for d in SEED["districts"]}
    crew_ids = {c["crew_id"] for c in SEED["crews"]}
    for s in SEED["segments"]:
        assert s["district"] in districts and s["priority_tier"] in (1, 2, 3)
        assert 55 < s["start"]["lat"] < 72 and -180 < s["start"]["lon"] < -129, s["segment_id"]
    for p in SEED["plows"]:
        assert p["home_depot"] in depot_ids and p["crew_id"] in crew_ids
        assert p["assigned_segment"] in seg_ids | {None}
    for t in SEED["dispatch_tickets"]:
        assert t["segment_id"] in seg_ids
    for a in SEED["public_alerts"]:
        assert set(a["segment_ids"]) <= seg_ids


def test_overview_and_reads(store: Store):
    ov = store.situation_overview()
    assert ov["districts"]["KEN"]["closed_segments"] == ["SEG-SEW-04"]
    assert ov["unassigned_tickets"][0]["ticket_id"] == "DT-1006"
    assert store.find_segment("turnagain pass")["matches"][0]["segment_id"] == "SEG-SEW-04"
    assert store.find_segment("SEG-GLN-02")["matches"][0]["name"].startswith("Glenn")
    assert "error" in store.find_segment("zzz nowhere")
    assert {c["segment_id"] for c in store.list_closures()["closures"]} == {"SEG-SEW-04", "SEG-HAT-01", "SEG-RIC-07"}
    assert store.active_storms("FAI")["storms"][0]["storm_id"] == "STM-2612-C"


def test_hours_of_service_blocks_dispatch(store: Store):
    plow = store.get_plow("PL-105")["plow"]
    assert plow["eligible_for_new_assignment"] is False
    res = store.propose_dispatch("PL-105", "SEG-SEW-01")
    assert res["status"] == "BLOCKED"
    assert any("ADS-SOP-004" in v for v in res["violations"])


def test_closed_avalanche_segment_blocks_dispatch(store: Store):
    res = store.propose_dispatch("PL-421", "SEG-SEW-04", "P1")
    assert res["status"] == "BLOCKED"
    assert any("ADS-SOP-006" in v for v in res["violations"])


def test_out_of_service_unit_blocked(store: Store):
    assert store.propose_dispatch("PL-111", "SEG-SEW-03")["status"] == "BLOCKED"


def test_dispatch_propose_then_commit(store: Store):
    res = store.propose_dispatch("PL-401", "SEG-KSP-01", "P2", "first pass")
    assert res["status"] == "PENDING_CONFIRMATION"
    aid = res["action_id"]
    # Nothing changed yet.
    assert store.get_plow("PL-401")["plow"]["status"] == "available"
    assert [a["action_id"] for a in store.list_actions("PENDING")["actions"]] == [aid]
    done = store.commit_action(aid, "operator")
    assert done["status"] == "COMMITTED"
    assert store.get_plow("PL-401")["plow"]["status"] == "en_route"
    ticket = done["result"]["ticket_id"]
    assert any(t["ticket_id"] == ticket for t in store.list_tickets()["tickets"])
    # Second commit is refused.
    assert "error" in store.commit_action(aid)


def test_cross_district_and_fuel_warnings(store: Store):
    res = store.propose_dispatch("PL-410", "SEG-STR-02")  # KEN unit, KEN road: no cross-district warning
    assert res["status"] == "PENDING_CONFIRMATION" and res["warnings"] == []
    res = store.propose_dispatch("PL-201", "SEG-GLN-03")  # ANC unit to MSU road
    assert any("cross-district" in w for w in res["warnings"])


def test_cancel(store: Store):
    aid = store.propose_dispatch("PL-301", "SEG-PAL-01")["action_id"]
    assert store.cancel_action(aid, "changed mind")["status"] == "CANCELLED"
    assert "error" in store.commit_action(aid)


def test_road_status_change_approvers(store: Store):
    res = store.propose_road_status_change("SEG-THN-01", "closed", "avalanche hazard high near Sheep Creek")
    assert res["approver_role"] == "Avalanche Program Supervisor"
    assert "15 minutes" in res["follow_up"]
    res = store.propose_road_status_change("SEG-SEW-04", "open", "avalanche control complete")
    assert "field inspection" in res["approver_role"]
    assert "error" in store.propose_road_status_change("SEG-SEW-04", "closed", "x")  # already closed
    assert "error" in store.propose_road_status_change("SEG-GLN-01", "closed", "  ")  # reason required
    assert "error" in store.propose_road_status_change("SEG-GLN-01", "flooded", "x")  # bad status


def test_road_status_commit(store: Store):
    aid = store.propose_road_status_change("SEG-GLC-02", "chains_required", "ice on grades")["action_id"]
    store.commit_action(aid)
    seg = store.find_segment("SEG-GLC-02")["matches"][0]
    assert seg["status"] == "chains_required" and aid in seg["notes"]


def test_public_alert_validation(store: Store):
    bad = store.propose_public_alert("SEVERE", "", "x" * 300, ["SEG-NOPE"], "", "")
    assert bad["status"] == "REJECTED"
    joined = " ".join(bad["problems"])
    for needle in ("severity", "headline", "public_action", "next_update", "unknown segment", "280"):
        assert needle in joined
    leak = store.propose_public_alert(
        "WARNING", "Seward Hwy closed", "Crew CR-420 is on scene. Use 511.", ["SEG-SEW-04"], "Delay travel", "11:00 AKST"
    )
    assert leak["status"] == "REJECTED" and "identifiers" in " ".join(leak["problems"])


def test_public_alert_commit(store: Store):
    res = store.propose_public_alert(
        "WARNING", "Seward Hwy closed at Turnagain Pass (MP 75-56)",
        "Seward Hwy closed MP 75-56 for avalanche control. Delay travel. Updates at 511.alaska.gov.",
        ["SEG-SEW-04"], "Delay travel to the Kenai Peninsula", "11:00 AKST",
    )
    assert res["status"] == "PENDING_CONFIRMATION" and res["approver_role"] == "District Superintendent"
    done = store.commit_action(res["action_id"])
    assert done["result"]["alert_id"] == "ALR-0003"
    assert store.list_alerts()["count"] == 3


def test_state_shared_between_store_instances(tmp_path):
    db = str(tmp_path / "shared.db")
    a, b = Store(db), Store(db)
    aid = a.propose_dispatch("PL-701", "SEG-GLC-01")["action_id"]
    assert b.commit_action(aid)["status"] == "COMMITTED"
    assert a.get_plow("PL-701")["plow"]["status"] == "en_route"
    a.reset()
    assert b.get_plow("PL-701")["plow"]["status"] == "available"
