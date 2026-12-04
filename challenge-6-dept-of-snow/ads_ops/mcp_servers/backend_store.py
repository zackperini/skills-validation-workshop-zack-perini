"""ADS backend: the simulated operations database behind the ads_backend MCP server.

Plain Python with no MCP or ADK imports, so it can be unit-tested directly.

State lives in one SQLite file (ADS_STATE_DB). Several MCP server processes
share it: each specialist agent starts its own copy of the server, and the hub
starts another one to commit actions, so a pending action proposed by one
process must be visible to the others. The file is seeded from data/seed.json
the first time it is opened, and `reset()` puts it back to the seed.

Write actions are two-step (human in the loop):
  propose_*      validates against the agency rules and stores a PENDING action
  commit_action  applies it, only after the operator confirms (the hub enforces
                 that in code, see ads_ops/guardrails.py)
"""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "seed.json"
DEFAULT_DB = str(Path(tempfile.gettempdir()) / "ads_ops_state.db")

ENTITY_KINDS = {
    # kind: (seed key, id field)
    "district": ("districts", "district_id"),
    "depot": ("depots", "depot_id"),
    "segment": ("segments", "segment_id"),
    "plow": ("plows", "plow_id"),
    "crew": ("crews", "crew_id"),
    "storm": ("storms", "storm_id"),
    "ticket": ("dispatch_tickets", "ticket_id"),
    "alert": ("public_alerts", "alert_id"),
}

# Internal identifiers that must never appear in public alert text (ADS-POL-003 / ADS-POL-007).
_INTERNAL_ID_RE = re.compile(r"\b(CR|OP)-\d+\b", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


class Store:
    """Access to the ADS operational state."""

    def __init__(self, db_path: str | None = None, seed_path: Path = SEED_PATH):
        self.db_path = db_path or DEFAULT_DB
        self.seed_path = seed_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS entities (
                    kind TEXT NOT NULL, id TEXT NOT NULL, doc TEXT NOT NULL,
                    PRIMARY KEY (kind, id));
                CREATE TABLE IF NOT EXISTS actions (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_id TEXT UNIQUE, kind TEXT, status TEXT, summary TEXT,
                    payload TEXT, approver_role TEXT, created TEXT, resolved TEXT,
                    resolved_by TEXT, result TEXT);
                """
            )
            seeded = con.execute("SELECT value FROM meta WHERE key='seeded'").fetchone()
        if not seeded:
            self.reset()

    # ------------------------------------------------------------------ plumbing
    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        try:
            con.execute("PRAGMA busy_timeout=30000")
            yield con
        finally:
            con.close()

    def reset(self) -> dict[str, Any]:
        """Restores the seed data and clears every action."""
        seed = json.loads(self.seed_path.read_text(encoding="utf-8"))
        with self._conn() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM entities")
            con.execute("DELETE FROM actions")
            con.execute("DELETE FROM sqlite_sequence WHERE name='actions'")
            for kind, (key, id_field) in ENTITY_KINDS.items():
                for doc in seed.get(key, []):
                    con.execute(
                        "INSERT INTO entities (kind, id, doc) VALUES (?, ?, ?)",
                        (kind, doc[id_field], json.dumps(doc)),
                    )
            for key in ("as_of", "agency", "disclaimer"):
                con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(seed.get(key))))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('rules', ?)", (json.dumps(seed["rules"]),))
            con.execute("INSERT OR REPLACE INTO meta VALUES ('seeded', ?)", (json.dumps(_now_iso()),))
            con.execute("COMMIT")
        return {"reset": True, "db_path": self.db_path}

    def _meta(self, key: str) -> Any:
        with self._conn() as con:
            row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    @property
    def rules(self) -> dict[str, Any]:
        return self._meta("rules")

    def _all(self, kind: str) -> list[dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute("SELECT doc FROM entities WHERE kind=? ORDER BY id", (kind,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def _get(self, kind: str, entity_id: str) -> dict[str, Any] | None:
        with self._conn() as con:
            row = con.execute(
                "SELECT doc FROM entities WHERE kind=? AND id=?", (kind, (entity_id or "").strip().upper())
            ).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def _put(con: sqlite3.Connection, kind: str, entity_id: str, doc: dict[str, Any]) -> None:
        con.execute("INSERT OR REPLACE INTO entities (kind, id, doc) VALUES (?, ?, ?)", (kind, entity_id, json.dumps(doc)))

    def _envelope(self, **payload: Any) -> dict[str, Any]:
        return {"as_of": self._meta("as_of"), "source": "ADS operations backend (synthetic data)", **payload}

    @staticmethod
    def _district(value: str) -> str:
        return (value or "").strip().upper()

    # ------------------------------------------------------------------ reads
    def situation_overview(self) -> dict[str, Any]:
        segments = self._all("segment")
        plows = self._all("plow")
        tickets = self._all("ticket")
        by_district = {}
        for d in self._all("district"):
            did = d["district_id"]
            dp = [p for p in plows if p["district"] == did]
            by_district[did] = {
                "name": d["name"],
                "plows_available": sum(p["status"] == "available" for p in dp),
                "plows_working": sum(p["status"] in ("plowing", "en_route") for p in dp),
                "plows_out_of_service": sum(p["status"] == "out_of_service" for p in dp),
                "closed_segments": [s["segment_id"] for s in segments if s["district"] == did and s["status"] == "closed"],
            }
        return self._envelope(
            storms=[{k: s[k] for k in ("storm_id", "name", "districts", "expected_end")} for s in self._all("storm")],
            districts=by_district,
            unassigned_tickets=[t for t in tickets if t["status"] == "unassigned"],
            pending_actions=len(self.list_actions(status="PENDING")["actions"]),
        )

    def active_storms(self, district: str = "") -> dict[str, Any]:
        d = self._district(district)
        storms = [s for s in self._all("storm") if not d or d in s["districts"]]
        return self._envelope(count=len(storms), storms=storms)

    def list_segments(self, district: str = "", route: str = "", status: str = "", priority_tier: int = 0) -> dict[str, Any]:
        d, r, st = self._district(district), _norm(route), (status or "").strip().lower()
        out = []
        for s in self._all("segment"):
            if d and s["district"] != d:
                continue
            if r and r not in _norm(s["route"]) and r not in _norm(s["name"]):
                continue
            if st and s["status"] != st:
                continue
            if priority_tier and s["priority_tier"] != int(priority_tier):
                continue
            out.append({k: s[k] for k in ("segment_id", "name", "district", "priority_tier", "mileposts", "status", "surface_condition", "snow_depth_in", "last_plowed")})
        return self._envelope(count=len(out), segments=out)

    def find_segment(self, query: str) -> dict[str, Any]:
        """Looks a segment up by id, or by words in its name/route/mileposts."""
        exact = self._get("segment", query)
        if exact:
            return self._envelope(matches=[exact])
        words = _norm(query).split()
        if not words:
            return {"error": "Give a segment id (e.g. SEG-GLN-01) or road words (e.g. 'Glenn Eagle River')."}
        scored = []
        for s in self._all("segment"):
            hay = _norm(f"{s['segment_id']} {s['name']} {s['route']} {s['mileposts']} {s['district']}")
            hits = sum(1 for w in words if w in hay)
            if hits:
                scored.append((hits, s))
        scored.sort(key=lambda x: (-x[0], x[1]["segment_id"]))
        if not scored:
            return {"error": f"No road segment matches '{query}'. Use list_road_segments to browse."}
        best = scored[0][0]
        return self._envelope(matches=[s for h, s in scored if h == best][:5])

    def list_closures(self, district: str = "") -> dict[str, Any]:
        d = self._district(district)
        closures = [s for s in self._all("segment") if s["status"] in ("closed", "restricted") and (not d or s["district"] == d)]
        alerts = self._all("alert")
        for c in closures:
            c["related_alerts"] = [a["alert_id"] for a in alerts if c["segment_id"] in a.get("segment_ids", [])]
        return self._envelope(count=len(closures), closures=closures)

    def _crew(self, crew_id: str | None) -> dict[str, Any] | None:
        return self._get("crew", crew_id) if crew_id else None

    def _eligibility(self, plow: dict[str, Any]) -> dict[str, Any]:
        rules = self.rules
        crew = self._crew(plow.get("crew_id")) or {}
        hours = float(crew.get("hours_on_shift", 0))
        reasons = []
        if plow["status"] not in rules["dispatchable_statuses"]:
            reasons.append(f"unit status is {plow['status']}")
        if hours >= rules["no_new_assignment_after_hours"]:
            reasons.append(
                f"crew has {hours:g} h on shift; no new assignments at or after "
                f"{rules['no_new_assignment_after_hours']} h (ADS-SOP-004)"
            )
        return {
            "eligible_for_new_assignment": not reasons,
            "reasons": reasons,
            "crew_hours_on_shift": hours,
            "duty_hours_remaining": max(0.0, rules["max_duty_hours"] - hours),
        }

    def fleet_status(self, district: str = "", status: str = "") -> dict[str, Any]:
        d, st = self._district(district), (status or "").strip().lower()
        out = []
        for p in self._all("plow"):
            if d and p["district"] != d:
                continue
            if st and p["status"] != st:
                continue
            out.append({**p, **self._eligibility(p)})
        return self._envelope(count=len(out), plows=out)

    def get_plow(self, plow_id: str) -> dict[str, Any]:
        p = self._get("plow", plow_id)
        if not p:
            return {"error": f"No plow with id '{plow_id}'."}
        return self._envelope(plow={**p, **self._eligibility(p)}, crew=self._crew(p.get("crew_id")))

    def list_tickets(self, status: str = "", district: str = "") -> dict[str, Any]:
        st, d = (status or "").strip().lower(), self._district(district)
        seg_district = {s["segment_id"]: s["district"] for s in self._all("segment")}
        out = [
            t for t in self._all("ticket")
            if (not st or t["status"] == st) and (not d or seg_district.get(t["segment_id"]) == d)
        ]
        return self._envelope(count=len(out), tickets=out)

    def list_alerts(self) -> dict[str, Any]:
        alerts = self._all("alert")
        return self._envelope(count=len(alerts), alerts=alerts)

    def list_depots(self, district: str = "") -> dict[str, Any]:
        d = self._district(district)
        depots = [x for x in self._all("depot") if not d or x["district"] == d]
        return self._envelope(count=len(depots), depots=depots)

    # ------------------------------------------------------------------ actions
    def _new_action(self, kind: str, summary: str, payload: dict[str, Any], approver_role: str) -> dict[str, Any]:
        with self._conn() as con:
            con.execute("BEGIN IMMEDIATE")
            cur = con.execute(
                "INSERT INTO actions (kind, status, summary, payload, approver_role, created) VALUES (?, 'PENDING', ?, ?, ?, ?)",
                (kind, summary, json.dumps(payload), approver_role, _now_iso()),
            )
            action_id = f"ACT-{cur.lastrowid:04d}"
            con.execute("UPDATE actions SET action_id=? WHERE seq=?", (action_id, cur.lastrowid))
            con.execute("COMMIT")
        return {
            "status": "PENDING_CONFIRMATION",
            "action_id": action_id,
            "kind": kind,
            "summary": summary,
            "approver_role": approver_role,
            "next_step": (
                f"Nothing has changed yet. Show this to the operator. It is applied only after the "
                f"operator replies 'confirm {action_id}' (or cancels it)."
            ),
        }

    def propose_dispatch(self, plow_id: str, segment_id: str, priority: str = "P2", notes: str = "") -> dict[str, Any]:
        plow = self._get("plow", plow_id)
        seg = self._get("segment", segment_id)
        if not plow:
            return {"error": f"No plow with id '{plow_id}'."}
        if not seg:
            return {"error": f"No road segment with id '{segment_id}'."}
        priority = (priority or "P2").strip().upper()
        if priority not in ("P1", "P2", "P3"):
            return {"error": "priority must be P1, P2 or P3."}
        violations, warnings = [], []
        elig = self._eligibility(plow)
        violations += elig["reasons"]
        if seg["status"] == "closed" and seg.get("avalanche_zone"):
            violations.append(
                "segment is closed in an avalanche zone; no plowing until the Avalanche Program "
                "Supervisor clears it (ADS-SOP-006)"
            )
        elif seg["status"] == "closed":
            violations.append("segment is closed and not maintained (ADS-SOP-002)")
        if plow["district"] != seg["district"]:
            warnings.append(
                f"cross-district assignment ({plow['district']} unit to {seg['district']} road): "
                "both district superintendents must be notified (ADS-SOP-005)"
            )
        if plow.get("fuel_pct", 100) < 25:
            warnings.append(f"fuel at {plow['fuel_pct']}%: refuel before departure (ADS-SOP-005)")
        if violations:
            return {
                "status": "BLOCKED",
                "plow_id": plow["plow_id"],
                "segment_id": seg["segment_id"],
                "violations": violations,
                "warnings": warnings,
                "hint": "Nothing was proposed. Choose another unit or road, or explain the rule to the operator.",
            }
        summary = (
            f"Dispatch {plow['plow_id']} ({plow['unit_type']}, {plow['district']}) to {seg['segment_id']} "
            f"{seg['name']} (Tier {seg['priority_tier']}) as {priority}."
        )
        result = self._new_action(
            "dispatch",
            summary,
            {"plow_id": plow["plow_id"], "segment_id": seg["segment_id"], "priority": priority, "notes": notes},
            "Duty Operations Supervisor (operator on shift)",
        )
        result["warnings"] = warnings
        result["crew_hours_on_shift"] = elig["crew_hours_on_shift"]
        return result

    def propose_road_status_change(self, segment_id: str, new_status: str, reason: str, estimated_reopen: str = "") -> dict[str, Any]:
        seg = self._get("segment", segment_id)
        if not seg:
            return {"error": f"No road segment with id '{segment_id}'."}
        new_status = (new_status or "").strip().lower()
        allowed = self.rules["road_statuses"]
        if new_status not in allowed:
            return {"error": f"new_status must be one of {allowed}."}
        if new_status == seg["status"]:
            return {"error": f"{seg['segment_id']} is already {new_status}."}
        if not (reason or "").strip():
            return {"error": "A reason is required for every road status change (ADS-SOP-002)."}
        if new_status == "closed":
            approver = (
                "Avalanche Program Supervisor" if seg.get("avalanche_zone") and "avalanche" in reason.lower()
                else self._district_superintendent(seg["district"])
            )
        elif seg["status"] == "closed":
            approver = f"{self._district_superintendent(seg['district'])}, after a field inspection"
        else:
            approver = "Duty Operations Supervisor (operator on shift)"
        summary = f"Change {seg['segment_id']} {seg['name']} from {seg['status']} to {new_status}: {reason.strip()}"
        result = self._new_action(
            "road_status",
            summary,
            {"segment_id": seg["segment_id"], "new_status": new_status, "reason": reason.strip(), "estimated_reopen": estimated_reopen},
            approver,
        )
        result["follow_up"] = (
            "ADS-SOP-002: a public alert must be issued within 15 minutes of a closure, restriction or reopening."
            if new_status != "open" or seg["status"] == "closed" else ""
        )
        return result

    def _district_superintendent(self, district_id: str) -> str:
        d = self._get("district", district_id)
        return d["superintendent_role"] if d else "District Superintendent"

    def propose_public_alert(
        self,
        severity: str,
        headline: str,
        sms_text: str,
        segment_ids: list[str],
        public_action: str,
        next_update: str,
        full_text: str = "",
    ) -> dict[str, Any]:
        rules = self.rules
        sev = (severity or "").strip().upper()
        problems = []
        if sev not in rules["alert_severities"]:
            problems.append(f"severity must be one of {sorted(rules['alert_severities'])}")
        for name, value in (("headline", headline), ("public_action", public_action), ("next_update", next_update), ("sms_text", sms_text)):
            if not (value or "").strip():
                problems.append(f"{name} is required (ADS-POL-003)")
        ids = [s.strip().upper() for s in (segment_ids or []) if s and s.strip()]
        if not ids:
            problems.append("at least one segment id is required (ADS-POL-003)")
        unknown = [s for s in ids if not self._get("segment", s)]
        if unknown:
            problems.append(f"unknown segment ids: {unknown}")
        if len(sms_text or "") > rules["alert_sms_max_chars"]:
            problems.append(f"sms_text is {len(sms_text)} characters; the limit is {rules['alert_sms_max_chars']} (ADS-POL-003)")
        text = " ".join([headline or "", sms_text or "", full_text or "", public_action or ""])
        if _INTERNAL_ID_RE.search(text):
            problems.append("remove internal crew/operator identifiers from public text (ADS-POL-007)")
        if problems:
            return {"status": "REJECTED", "problems": problems, "hint": "Fix the draft and propose it again."}
        summary = f"Publish {sev} alert: {headline.strip()} (segments {', '.join(ids)}; next update {next_update.strip()})."
        return self._new_action(
            "public_alert",
            summary,
            {
                "severity": sev, "headline": headline.strip(), "sms_text": sms_text.strip(), "segment_ids": ids,
                "public_action": public_action.strip(), "next_update": next_update.strip(), "full_text": (full_text or "").strip(),
            },
            rules["alert_severities"][sev],
        )

    def _action(self, action_id: str) -> dict[str, Any] | None:
        with self._conn() as con:
            row = con.execute(
                "SELECT action_id, kind, status, summary, payload, approver_role, created, resolved, resolved_by, result "
                "FROM actions WHERE action_id=?",
                ((action_id or "").strip().upper(),),
            ).fetchone()
        if not row:
            return None
        keys = ("action_id", "kind", "status", "summary", "payload", "approver_role", "created", "resolved", "resolved_by", "result")
        rec = dict(zip(keys, row))
        rec["payload"] = json.loads(rec["payload"] or "{}")
        rec["result"] = json.loads(rec["result"]) if rec["result"] else None
        return rec

    def list_actions(self, status: str = "", limit: int = 20) -> dict[str, Any]:
        with self._conn() as con:
            if status:
                rows = con.execute(
                    "SELECT action_id FROM actions WHERE status=? ORDER BY seq DESC LIMIT ?", (status.upper(), int(limit))
                ).fetchall()
            else:
                rows = con.execute("SELECT action_id FROM actions ORDER BY seq DESC LIMIT ?", (int(limit),)).fetchall()
        return {"actions": [self._action(r[0]) for r in rows]}

    def _resolve(self, action_id: str, status: str, by: str, result: dict[str, Any] | None) -> None:
        with self._conn() as con:
            con.execute(
                "UPDATE actions SET status=?, resolved=?, resolved_by=?, result=? WHERE action_id=?",
                (status, _now_iso(), by, json.dumps(result) if result else None, action_id),
            )

    def cancel_action(self, action_id: str, reason: str = "") -> dict[str, Any]:
        rec = self._action(action_id)
        if not rec:
            return {"error": f"No action with id '{action_id}'."}
        if rec["status"] != "PENDING":
            return {"error": f"{rec['action_id']} is {rec['status']}, not PENDING."}
        self._resolve(rec["action_id"], "CANCELLED", "operator", {"reason": reason})
        return {"status": "CANCELLED", "action_id": rec["action_id"], "summary": rec["summary"]}

    def commit_action(self, action_id: str, confirmed_by: str = "operator") -> dict[str, Any]:
        rec = self._action(action_id)
        if not rec:
            return {"error": f"No action with id '{action_id}'."}
        if rec["status"] != "PENDING":
            return {"error": f"{rec['action_id']} is {rec['status']}, not PENDING; nothing was changed."}
        p = rec["payload"]
        now = _now_iso()
        with self._conn() as con:
            con.execute("BEGIN IMMEDIATE")
            if rec["kind"] == "dispatch":
                plow = json.loads(con.execute("SELECT doc FROM entities WHERE kind='plow' AND id=?", (p["plow_id"],)).fetchone()[0])
                if plow["status"] not in self.rules["dispatchable_statuses"]:
                    con.execute("ROLLBACK")
                    return {"error": f"{plow['plow_id']} is now {plow['status']}; propose again."}
                n = con.execute("SELECT COUNT(*) FROM entities WHERE kind='ticket'").fetchone()[0]
                ticket_id = f"DT-{1001 + n}"
                plow.update(status="en_route", assigned_segment=p["segment_id"])
                self._put(con, "plow", plow["plow_id"], plow)
                self._put(con, "ticket", ticket_id, {
                    "ticket_id": ticket_id, "plow_id": plow["plow_id"], "segment_id": p["segment_id"],
                    "priority": p["priority"], "status": "dispatched", "created": now, "notes": p.get("notes", ""),
                    "action_id": rec["action_id"],
                })
                result = {"ticket_id": ticket_id, "plow_id": plow["plow_id"], "plow_status": "en_route", "segment_id": p["segment_id"]}
            elif rec["kind"] == "road_status":
                seg = json.loads(con.execute("SELECT doc FROM entities WHERE kind='segment' AND id=?", (p["segment_id"],)).fetchone()[0])
                old = seg["status"]
                seg["status"] = p["new_status"]
                seg["notes"] = f"{p['reason']} (changed {now} via {rec['action_id']})" + (
                    f" Estimated reopening: {p['estimated_reopen']}." if p.get("estimated_reopen") else ""
                )
                self._put(con, "segment", seg["segment_id"], seg)
                result = {"segment_id": seg["segment_id"], "old_status": old, "new_status": seg["status"]}
            elif rec["kind"] == "public_alert":
                n = con.execute("SELECT COUNT(*) FROM entities WHERE kind='alert'").fetchone()[0]
                alert_id = f"ALR-{n + 1:04d}"
                self._put(con, "alert", alert_id, {
                    "alert_id": alert_id, **p, "published": now,
                    "approved_by_role": rec["approver_role"], "action_id": rec["action_id"],
                })
                result = {"alert_id": alert_id, "published": now, "severity": p["severity"]}
            else:  # pragma: no cover
                con.execute("ROLLBACK")
                return {"error": f"Unknown action kind {rec['kind']}"}
            con.execute(
                "UPDATE actions SET status='COMMITTED', resolved=?, resolved_by=?, result=? WHERE action_id=?",
                (now, confirmed_by or "operator", json.dumps(result), rec["action_id"]),
            )
            con.execute("COMMIT")
        return {"status": "COMMITTED", "action_id": rec["action_id"], "summary": rec["summary"], "result": result}


if __name__ == "__main__":  # python backend_store.py --reset [--db PATH]
    import argparse
    import os

    ap = argparse.ArgumentParser(description="Inspect or reset the ADS backend state file.")
    ap.add_argument("--db", default=os.getenv("ADS_STATE_DB") or DEFAULT_DB)
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    store = Store(a.db)
    if a.reset:
        print(json.dumps(store.reset()))
    print(json.dumps({"db": a.db, "pending": len(store.list_actions("PENDING")["actions"])}))
