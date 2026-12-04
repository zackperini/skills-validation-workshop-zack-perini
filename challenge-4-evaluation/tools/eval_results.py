"""Collects, merges and inspects `adk eval` result files.

`adk eval harvest_agent_v1 ...` writes each run to
harvest_agent_v1/.adk/eval_history/<name>.evalset_result.json. Stage 02 runs the
eval in small batches, so a version's results are spread over several files.
This module moves them to results/<version>/runs/ and merges them: for each
case the newest *complete* result wins (all metrics scored), so a rerun of only
the missing cases fills the gaps without disturbing finished ones.

CLI:
  python -m tools.eval_results collect v1
  python -m tools.eval_results batches v1 --size 5 [--only-missing]
  python -m tools.eval_results status v1
  python -m tools.eval_results meta v1
"""

from __future__ import annotations

import argparse
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tools.common import EVALSET, REPO_ROOT, RESULTS_DIR, load_json

STATUS_NAMES = {1: "PASSED", 2: "FAILED", 3: "NOT_EVALUATED", 4: "INFORMATIONAL"}


def _get(d: dict, snake: str, default=None):
    """Reads a key in either snake_case or the camelCase ADK may emit."""
    if snake in d:
        return d[snake]
    parts = snake.split("_")
    camel = parts[0] + "".join(p.title() for p in parts[1:])
    return d.get(camel, default)


def status_name(value) -> str:
    if isinstance(value, int):
        return STATUS_NAMES.get(value, str(value))
    text = str(value or "")
    return text.split(".")[-1].upper() if text else "NOT_EVALUATED"


def _content_text(content: dict | None) -> str:
    if not content:
        return ""
    return "".join(p.get("text") or "" for p in content.get("parts") or [] if not p.get("thought"))


@dataclass
class MetricResult:
    name: str
    score: float | None
    threshold: float | None
    status: str
    rubric_scores: list[dict] = field(default_factory=list)


@dataclass
class CaseResult:
    eval_id: str
    status: str
    metrics: dict[str, MetricResult]
    question: str
    response: str
    reference: str
    run_file: str
    run_timestamp: float

    @property
    def graded_metrics(self) -> dict[str, MetricResult]:
        """The metrics that decide pass/fail. ADK also adds informational
        efficiency metrics (token usage, duration) that never pass or fail."""
        return {k: m for k, m in self.metrics.items() if m.status != "INFORMATIONAL"}

    @property
    def complete(self) -> bool:
        graded = self.graded_metrics
        return self.status in ("PASSED", "FAILED") and bool(graded) and all(
            m.score is not None for m in graded.values()
        )

    @property
    def passed(self) -> bool:
        return self.status == "PASSED"


def parse_run(path: Path) -> list[CaseResult]:
    data = load_json(path)
    ts = float(_get(data, "creation_timestamp", 0.0) or path.stat().st_mtime)
    cases = []
    for cr in _get(data, "eval_case_results", []) or []:
        metrics = {}
        for m in _get(cr, "overall_eval_metric_results", []) or []:
            details = _get(m, "details", {}) or {}
            name = _get(m, "metric_name")
            metrics[name] = MetricResult(
                name=name,
                score=_get(m, "score"),
                threshold=_get(m, "threshold"),
                status=status_name(_get(m, "eval_status")),
                rubric_scores=_get(details, "rubric_scores", []) or [],
            )
        question = response = reference = ""
        per_inv = _get(cr, "eval_metric_result_per_invocation", []) or []
        # For rubric metrics, the overall result only carries a placeholder
        # rationale ("aggregated score..."); the judge's real reasons are in the
        # per-invocation results. Every case here is a single turn.
        if len(per_inv) == 1:
            for pm in _get(per_inv[0], "eval_metric_results", []) or []:
                pm_scores = _get(_get(pm, "details", {}) or {}, "rubric_scores", []) or []
                pm_name = _get(pm, "metric_name")
                if pm_scores and pm_name in metrics:
                    metrics[pm_name].rubric_scores = pm_scores
        if per_inv:
            actual = _get(per_inv[0], "actual_invocation", {}) or {}
            expected = _get(per_inv[0], "expected_invocation", {}) or {}
            question = _content_text(_get(expected, "user_content") or _get(actual, "user_content"))
            response = _content_text(_get(actual, "final_response"))
            reference = _content_text(_get(expected, "final_response"))
        cases.append(
            CaseResult(
                eval_id=_get(cr, "eval_id"),
                status=status_name(_get(cr, "final_eval_status")),
                metrics=metrics,
                question=question,
                response=response,
                reference=reference,
                run_file=path.name,
                run_timestamp=ts,
            )
        )
    return cases


def runs_dir(version: str, results_dir: Path = RESULTS_DIR) -> Path:
    return results_dir / version / "runs"


def merged_results(version: str, results_dir: Path = RESULTS_DIR) -> dict[str, CaseResult]:
    """Newest complete result per case; if none is complete, the newest attempt."""
    best: dict[str, CaseResult] = {}
    files = sorted(runs_dir(version, results_dir).glob("*.evalset_result.json"))
    for path in files:
        for case in parse_run(path):
            current = best.get(case.eval_id)
            if current is None:
                best[case.eval_id] = case
            elif case.complete and (not current.complete or case.run_timestamp >= current.run_timestamp):
                best[case.eval_id] = case
            elif not case.complete and not current.complete and case.run_timestamp >= current.run_timestamp:
                best[case.eval_id] = case
    return best


def all_case_ids(evalset: Path = EVALSET) -> list[str]:
    data = load_json(evalset)
    return [_get(c, "eval_id") for c in _get(data, "eval_cases", [])]


def missing_case_ids(version: str, ids: list[str], results_dir: Path = RESULTS_DIR) -> list[str]:
    merged = merged_results(version, results_dir)
    return [i for i in ids if i not in merged or not merged[i].complete]


def batches(ids: list[str], size: int) -> list[list[str]]:
    size = max(1, size)
    return [ids[i : i + size] for i in range(0, len(ids), size)]


def collect(version: str, repo_root: Path = REPO_ROOT, results_dir: Path = RESULTS_DIR) -> list[Path]:
    """Moves new result files from the agent folder into results/<version>/runs/."""
    src = repo_root / f"harvest_agent_{version}" / ".adk" / "eval_history"
    dest = runs_dir(version, results_dir)
    dest.mkdir(parents=True, exist_ok=True)
    moved = []
    for f in sorted(src.glob("*.evalset_result.json")) if src.exists() else []:
        target = dest / f.name
        shutil.move(str(f), target)
        moved.append(target)
    return moved


def write_run_meta(version: str, results_dir: Path = RESULTS_DIR) -> Path:
    """Records which models and settings produced this version's results."""
    import datetime as dt

    from harvest_core.config import Settings
    from tools.common import write_json

    s = Settings.from_env()
    path = results_dir / version / "run_meta.json"
    history = load_json(path).get("runs", []) if path.exists() else []
    history.append(
        {
            "agent_model": s.agent_model,
            "judge_model": s.judge_model,
            "judge_num_samples": s.judge_num_samples,
            "include_vertex_safety": s.include_vertex_safety,
            "started_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
    )
    write_json(path, {"version": version, "runs": history})
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_collect = sub.add_parser("collect")
    p_collect.add_argument("version")
    p_batches = sub.add_parser("batches")
    p_batches.add_argument("version")
    p_batches.add_argument("--size", type=int, default=5)
    p_batches.add_argument("--only-missing", action="store_true")
    p_status = sub.add_parser("status")
    p_status.add_argument("version")
    p_meta = sub.add_parser("meta")
    p_meta.add_argument("version")
    args = parser.parse_args(argv)

    if args.cmd == "meta":
        write_run_meta(args.version)
        return 0

    if args.cmd == "collect":
        moved = collect(args.version)
        print(f"Collected {len(moved)} result file(s) into results/{args.version}/runs/", file=sys.stderr)
        return 0

    ids = all_case_ids()
    if args.cmd == "batches":
        chosen = missing_case_ids(args.version, ids) if args.only_missing else ids
        for batch in batches(chosen, args.size):
            print(",".join(batch))
        return 0

    merged = merged_results(args.version)
    missing = missing_case_ids(args.version, ids)
    done = len(ids) - len(missing)
    passed = sum(1 for i in ids if i in merged and merged[i].complete and merged[i].passed)
    print(f"{args.version}: {done}/{len(ids)} cases fully scored, {passed} passed.")
    if missing:
        print(f"  not yet scored: {', '.join(missing)}")
        print(f"  fill the gaps with: scripts/02_eval.sh {args.version} --missing")
    return 0


if __name__ == "__main__":
    sys.exit(main())
