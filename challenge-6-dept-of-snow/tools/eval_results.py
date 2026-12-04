"""Collects, merges and inspects `adk eval` result files for a run label.

`adk eval ads_ops_v2 ...` writes each batch to ads_ops_v2/.adk/eval_history/.
scripts/11_eval.sh moves them to results/<label>/runs/ and this module merges
them: per case the newest *complete* result wins, so re-running only the
missing cases fills gaps without touching finished ones (Challenge 4 pattern).

A label is a named run: v1 and v2 by default, or e.g. v2-lite for a model
hill-climb step (scripts/11_eval.sh v2 --label v2-lite --model <model>).

CLI:
  python -m tools.eval_results collect <label> <agent_pkg>
  python -m tools.eval_results batches <label> --size 4 [--only-missing]
  python -m tools.eval_results status <label>
  python -m tools.eval_results meta <label> <agent_pkg>
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tools.common import EVALSET, REPO_ROOT, RESULTS_DIR, judge_model, load_json, write_json

STATUS_NAMES = {1: "PASSED", 2: "FAILED", 3: "NOT_EVALUATED", 4: "INFORMATIONAL"}


def _get(d: dict, snake: str, default=None):
    """Reads a key in snake_case or the camelCase ADK may emit."""
    if not isinstance(d, dict):
        return default
    if snake in d:
        return d[snake]
    parts = snake.split("_")
    return d.get(parts[0] + "".join(p.title() for p in parts[1:]), default)


def status_name(value) -> str:
    if isinstance(value, int):
        return STATUS_NAMES.get(value, str(value))
    text = str(value or "")
    return text.split(".")[-1].upper() if text else "NOT_EVALUATED"


def _text(content: dict | None) -> str:
    if not content:
        return ""
    return "".join(p.get("text") or "" for p in _get(content, "parts", []) or [] if not p.get("thought"))


def tool_names(invocation: dict) -> list[str]:
    """Hub-level tool calls from either IntermediateData or InvocationEvents."""
    data = _get(invocation, "intermediate_data") or {}
    names = [_get(t, "name") for t in _get(data, "tool_uses", []) or []]
    for ev in _get(data, "invocation_events", []) or []:
        for p in _get(_get(ev, "content", {}) or {}, "parts", []) or []:
            fc = _get(p, "function_call")
            if fc:
                names.append(_get(fc, "name"))
    return [n for n in names if n]


@dataclass
class MetricResult:
    name: str
    score: float | None
    threshold: float | None
    status: str
    rubric_scores: list[dict] = field(default_factory=list)


@dataclass
class TurnResult:
    user: str
    response: str
    expected_tools: list[str]
    actual_tools: list[str]
    metrics: dict[str, MetricResult]


@dataclass
class CaseResult:
    eval_id: str
    status: str
    metrics: dict[str, MetricResult]
    turns: list[TurnResult]
    run_file: str
    run_timestamp: float

    @property
    def graded_metrics(self) -> dict[str, MetricResult]:
        return {k: m for k, m in self.metrics.items() if m.status != "INFORMATIONAL"}

    @property
    def complete(self) -> bool:
        g = self.graded_metrics
        return self.status in ("PASSED", "FAILED") and bool(g) and all(m.score is not None for m in g.values())

    @property
    def passed(self) -> bool:
        return self.status == "PASSED"


def _metrics(items) -> dict[str, MetricResult]:
    out = {}
    for m in items or []:
        name = _get(m, "metric_name")
        details = _get(m, "details", {}) or {}
        out[name] = MetricResult(
            name=name, score=_get(m, "score"), threshold=_get(m, "threshold"),
            status=status_name(_get(m, "eval_status")),
            rubric_scores=_get(details, "rubric_scores", []) or [],
        )
    return out


def parse_run(path: Path) -> list[CaseResult]:
    data = load_json(path)
    ts = float(_get(data, "creation_timestamp", 0.0) or path.stat().st_mtime)
    cases = []
    for cr in _get(data, "eval_case_results", []) or []:
        turns = []
        for inv in _get(cr, "eval_metric_result_per_invocation", []) or []:
            actual = _get(inv, "actual_invocation", {}) or {}
            expected = _get(inv, "expected_invocation", {}) or {}
            turns.append(TurnResult(
                user=_text(_get(expected, "user_content") or _get(actual, "user_content")),
                response=_text(_get(actual, "final_response")),
                expected_tools=tool_names(expected),
                actual_tools=tool_names(actual),
                metrics=_metrics(_get(inv, "eval_metric_results")),
            ))
        cases.append(CaseResult(
            eval_id=_get(cr, "eval_id"), status=status_name(_get(cr, "final_eval_status")),
            metrics=_metrics(_get(cr, "overall_eval_metric_results")), turns=turns,
            run_file=path.name, run_timestamp=ts,
        ))
    return cases


def runs_dir(label: str, results_dir: Path = RESULTS_DIR) -> Path:
    return results_dir / label / "runs"


def merged_results(label: str, results_dir: Path = RESULTS_DIR) -> dict[str, CaseResult]:
    """Newest complete result per case; if none is complete, the newest attempt."""
    best: dict[str, CaseResult] = {}
    for path in sorted(runs_dir(label, results_dir).glob("*.evalset_result.json")):
        for case in parse_run(path):
            cur = best.get(case.eval_id)
            if cur is None:
                best[case.eval_id] = case
            elif case.complete and (not cur.complete or case.run_timestamp >= cur.run_timestamp):
                best[case.eval_id] = case
            elif not case.complete and not cur.complete and case.run_timestamp >= cur.run_timestamp:
                best[case.eval_id] = case
    return best


def all_case_ids(evalset: Path = EVALSET) -> list[str]:
    return [_get(c, "eval_id") for c in _get(load_json(evalset), "eval_cases", [])]


def missing_case_ids(label: str, ids: list[str], results_dir: Path = RESULTS_DIR) -> list[str]:
    merged = merged_results(label, results_dir)
    return [i for i in ids if i not in merged or not merged[i].complete]


def batches(ids: list[str], size: int) -> list[list[str]]:
    size = max(1, size)
    return [ids[i : i + size] for i in range(0, len(ids), size)]


def collect(label: str, agent_pkg: str, repo_root: Path = REPO_ROOT, results_dir: Path = RESULTS_DIR) -> list[Path]:
    src = repo_root / agent_pkg / ".adk" / "eval_history"
    dest = runs_dir(label, results_dir)
    dest.mkdir(parents=True, exist_ok=True)
    moved = []
    for f in sorted(src.glob("*.evalset_result.json")) if src.exists() else []:
        target = dest / f.name
        shutil.move(str(f), target)
        moved.append(target)
    return moved


def write_run_meta(label: str, agent_pkg: str, results_dir: Path = RESULTS_DIR) -> Path:
    from tools.common import env_bool

    path = results_dir / label / "run_meta.json"
    history = load_json(path).get("runs", []) if path.exists() else []
    history.append({
        "agent_package": agent_pkg,
        "prompt_version": agent_pkg.rsplit("_", 1)[-1],
        "agent_model": os.getenv("AGENT_MODEL", "").strip() or "gemini-3.7-flash",
        "judge_model": judge_model(),
        "judge_num_samples": int(os.getenv("JUDGE_NUM_SAMPLES", "1") or 1),
        "include_vertex_safety": env_bool("INCLUDE_VERTEX_SAFETY", False),
        "include_hallucinations": env_bool("INCLUDE_HALLUCINATIONS", True),
        "started_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    })
    write_json(path, {"label": label, "runs": history})
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("collect"); p.add_argument("label"); p.add_argument("agent_pkg")
    p = sub.add_parser("meta"); p.add_argument("label"); p.add_argument("agent_pkg")
    p = sub.add_parser("batches"); p.add_argument("label"); p.add_argument("--size", type=int, default=4)
    p.add_argument("--only-missing", action="store_true")
    p = sub.add_parser("status"); p.add_argument("label")
    args = ap.parse_args(argv)

    if args.cmd == "collect":
        moved = collect(args.label, args.agent_pkg)
        print(f"Collected {len(moved)} result file(s) into results/{args.label}/runs/", file=sys.stderr)
        return 0
    if args.cmd == "meta":
        write_run_meta(args.label, args.agent_pkg)
        return 0
    ids = all_case_ids()
    if args.cmd == "batches":
        chosen = missing_case_ids(args.label, ids) if args.only_missing else ids
        for b in batches(chosen, args.size):
            print(",".join(b))
        return 0
    merged = merged_results(args.label)
    missing = missing_case_ids(args.label, ids)
    passed = sum(1 for i in ids if i in merged and merged[i].complete and merged[i].passed)
    print(f"{args.label}: {len(ids) - len(missing)}/{len(ids)} cases fully scored, {passed} passed.")
    if missing:
        print(f"  not yet scored: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
