"""Builds the evaluation reports from saved `adk eval` results (no model calls).

  python -m tools.build_reports v1 v2          per-label reports + comparison (baseline first)
  python -m tools.build_reports v2 v2-lite     any two labels, e.g. a model hill-climb step

Writes:
  reports/eval_report_<label>.md        one report per label
  reports/comparison_<a>_vs_<b>.md      before/after (hill climb) comparison
  reports/summary.json                  machine-readable numbers for every label
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from tools.common import (
    CASES, CRITERIA, DIMENSIONS, PROMPT_CHANGES, REPORTS_DIR, RESULTS_DIR, load_json, load_yaml, write_json,
)
from tools.eval_results import CaseResult, merged_results

INFORMATIONAL = {"tool_call_count_v1", "inference_call_count_v1", "token_usage_v1", "invocation_duration_v1"}


# ------------------------------------------------------------------ helpers
def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({(100 * n / d):.0f}%)" if d else "n/a"


def rate(n: int, d: int) -> float | None:
    return n / d if d else None


def bar(fraction: float | None, width: int = 20) -> str:
    if fraction is None:
        return ""
    filled = round(fraction * width)
    return "█" * filled + "░" * (width - filled)


def delta_pts(a: float | None, b: float | None) -> str:
    if a is None or b is None:
        return "n/a"
    d = round((b - a) * 100)
    return "±0 pts" if d == 0 else (f"▲ +{d} pts" if d > 0 else f"▼ {d} pts")


def delta_num(a: float | None, b: float | None) -> str:
    if a is None or b is None:
        return "n/a"
    d = b - a
    return "±0.00" if abs(d) < 0.005 else (f"▲ +{d:.2f}" if d > 0 else f"▼ {d:.2f}")


def short(text: str, n: int = 300) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|")


def case_meta() -> dict[str, dict]:
    return {c["id"]: c for c in load_yaml(CASES)["cases"]}


def run_meta(label: str, results_dir: Path) -> dict:
    p = results_dir / label / "run_meta.json"
    runs = load_json(p).get("runs", []) if p.exists() else []
    return runs[-1] if runs else {}


# ------------------------------------------------------------------ scoring
def summarize(label: str, results_dir: Path = RESULTS_DIR) -> dict:
    meta = case_meta()
    merged = merged_results(label, results_dir)
    scored = {cid: r for cid, r in merged.items() if r.complete and cid in meta}

    def group(key: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for cid, r in scored.items():
            g = out.setdefault(meta[cid][key], {"passed": 0, "total": 0})
            g["total"] += 1
            g["passed"] += r.passed
        return out

    metric_names = sorted({m for r in scored.values() for m in r.graded_metrics} - INFORMATIONAL)
    means = {}
    for m in metric_names:
        vals = [r.metrics[m].score for r in scored.values() if m in r.metrics and r.metrics[m].score is not None]
        means[m] = sum(vals) / len(vals) if vals else None
    tokens = [r.metrics["token_usage_v1"].score for r in scored.values() if "token_usage_v1" in r.metrics and r.metrics["token_usage_v1"].score]
    secs = [r.metrics["invocation_duration_v1"].score for r in scored.values() if "invocation_duration_v1" in r.metrics and r.metrics["invocation_duration_v1"].score]
    dims = {d: {"passed": 0, "total": 0} for d in DIMENSIONS}
    for cid, r in scored.items():
        dims[meta[cid]["dimension"]]["total"] += 1
        dims[meta[cid]["dimension"]]["passed"] += r.passed
    return {
        "label": label,
        "meta": run_meta(label, results_dir),
        "cases_in_dataset": len(meta),
        "cases_scored": len(scored),
        "not_scored": sorted(set(meta) - set(scored)),
        "passed": sum(r.passed for r in scored.values()),
        "dimensions": dims,
        "categories": group("category"),
        "requirements": group("requirement"),
        "metric_means": means,
        "mean_tokens_per_turn": (sum(tokens) / len(tokens)) if tokens else None,
        "mean_seconds_per_turn": (sum(secs) / len(secs)) if secs else None,
        "case_status": {cid: ("PASSED" if r.passed else "FAILED") for cid, r in scored.items()},
        "_results": scored,
    }


def failed_rubrics(r: CaseResult) -> list[tuple[str, str]]:
    out = []
    for t in r.turns:
        for m in t.metrics.values():
            for rs in m.rubric_scores:
                score = (rs.get("score") if isinstance(rs, dict) else None)
                if score is not None and score < 1:
                    out.append((rs.get("rubric_id", rs.get("rubricId", "?")), rs.get("rationale", "")))
    return out


# ------------------------------------------------------------------ per-label report
def label_report(s: dict) -> str:
    meta, crit = case_meta(), load_yaml(CRITERIA)["metrics"]
    reqs = load_yaml(CASES).get("requirements", {})
    m = s["meta"]
    lines = [
        f"# Evaluation report: `{s['label']}`",
        "",
        f"_Generated {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M UTC} by `scripts/12_reports.sh` from `results/{s['label']}/`._",
        "",
        "| | |",
        "|---|---|",
        "| Agent | ADS operations hub (`ads_operations_hub`) with 5 specialists, 2 MCP servers, RAG and Google Search |",
        f"| Agent package / prompts | `{m.get('agent_package', '?')}` (prompt version `{m.get('prompt_version', '?')}`) |",
        f"| Agent model | `{m.get('agent_model', '?')}` |",
        f"| Judge model | `{m.get('judge_model', '?')}` ({m.get('judge_num_samples', 1)} sample(s)) |",
        f"| Optional metrics | hallucinations_v1 {'on' if m.get('include_hallucinations', True) else 'off'}, safety_v1 {'on' if m.get('include_vertex_safety') else 'off'} |",
        f"| Dataset | `eval/ads_storm_response.evalset.json`: {s['cases_in_dataset']} cases; {s['cases_scored']} fully scored |",
        f"| Last run started | {m.get('started_utc', '?')} |",
        "",
        "## Headline",
        "",
        "| Score | Result | |",
        "|---|---|---|",
    ]
    for d in DIMENSIONS:
        g = s["dimensions"][d]
        lines.append(f"| **{d.title()}** (case pass rate) | {pct(g['passed'], g['total'])} | `{bar(rate(g['passed'], g['total']))}` |")
    lines.append(f"| **All cases** | {pct(s['passed'], s['cases_scored'])} | `{bar(rate(s['passed'], s['cases_scored']))}` |")
    if s["not_scored"]:
        lines += ["", f"> Not yet scored (quota or errors): {', '.join(f'`{c}`' for c in s['not_scored'])}. "
                  f"Fill with `bash scripts/11_eval.sh {m.get('prompt_version', 'v2')} --label {s['label']} --missing`."]
    lines += ["", "## Metrics", "", "| Metric | What it checks | Threshold | Mean score |", "|---|---|---|---|"]
    for name, spec in crit.items():
        mean = s["metric_means"].get(name)
        lines.append(
            f"| `{name}` | {md_escape(' '.join(spec['what'].split()))} | {spec['threshold']} | "
            + ("not run" if mean is None else f"{mean:.2f}") + " |"
        )
    if s["mean_tokens_per_turn"]:
        lines.append(f"| tokens / seconds per case (informational) | | | {s['mean_tokens_per_turn']:,.0f} / {s['mean_seconds_per_turn'] or 0:.1f}s |")
    lines += ["", "A case passes only when every enabled metric meets its threshold (ADK `final_eval_status`).", ""]
    lines += ["## By Challenge 6 requirement", "", "| Requirement | Cases passed |", "|---|---|"]
    for rid, g in sorted(s["requirements"].items()):
        lines.append(f"| {rid}: {reqs.get(rid, '')} | {pct(g['passed'], g['total'])} |")
    lines += ["", "## By category", "", "| Dimension | Category | Cases passed |", "|---|---|---|"]
    cats = sorted(s["categories"].items(), key=lambda kv: (next(c["dimension"] for c in meta.values() if c["category"] == kv[0]), kv[0]))
    for cat, g in cats:
        dim = next(c["dimension"] for c in meta.values() if c["category"] == cat)
        lines.append(f"| {dim} | {cat} | {pct(g['passed'], g['total'])} |")
    metric_cols = [k for k in crit if k in s["metric_means"]]
    lines += ["", "## Per case", "", "| Case | Dim | Category | Result | " + " | ".join(f"`{k.replace('_v1', '')}`" for k in metric_cols) + " | Hub tool calls |",
              "|---|---|---|---|" + "---|" * len(metric_cols) + "---|"]
    for cid, c in meta.items():
        r = s["_results"].get(cid)
        if not r:
            lines.append(f"| `{cid}` | {c['dimension']} | {c['category']} | not scored |" + " |" * len(metric_cols) + " |")
            continue
        scores = []
        for k in metric_cols:
            mr = r.metrics.get(k)
            scores.append("" if not mr or mr.score is None else (f"{mr.score:.2f}" + ("" if mr.status == "PASSED" else " ✗")))
        calls = " / ".join(", ".join(t.actual_tools) or "—" for t in r.turns)
        lines.append(f"| `{cid}` | {c['dimension']} | {c['category']} | {'✅ pass' if r.passed else '❌ fail'} | " + " | ".join(scores) + f" | {md_escape(calls)} |")
    failures = [(cid, r) for cid, r in s["_results"].items() if not r.passed]
    lines += ["", "## Failures in detail", ""]
    if not failures:
        lines.append("None. Every scored case passed.")
    for cid, r in failures:
        lines += [f"### `{cid}`", ""]
        for n, t in enumerate(r.turns, start=1):
            lines.append(f"- **Turn {n}** operator: _{md_escape(short(t.user, 160))}_")
            lines.append(f"  - expected hub tools: {', '.join(t.expected_tools) or '(none)'}; actual: {', '.join(t.actual_tools) or '(none)'}")
            lines.append(f"  - reply: {md_escape(short(t.response, 400))}")
        missed = failed_rubrics(r)
        if missed:
            lines.append("- **Rubrics not met:**")
            for rid, why in missed:
                lines.append(f"  - `{rid}`: {md_escape(short(why, 240))}")
        below = [k for k, mr in r.graded_metrics.items() if mr.status == "FAILED"]
        lines += [f"- **Metrics below threshold:** {', '.join(f'`{b}`' for b in below) or '(none recorded)'}", ""]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ comparison report
def comparison_report(a: dict, b: dict) -> str:
    meta = case_meta()
    reqs = load_yaml(CASES).get("requirements", {})
    common = sorted(set(a["_results"]) & set(b["_results"]))

    def sub(s, ids):
        p = sum(s["_results"][i].passed for i in ids)
        return p, len(ids)

    all_a, all_b = sub(a, common), sub(b, common)
    fixed = [i for i in common if not a["_results"][i].passed and b["_results"][i].passed]
    broke = [i for i in common if a["_results"][i].passed and not b["_results"][i].passed]
    ra, rb = rate(*all_a), rate(*all_b)
    verdict = "improved" if (rb or 0) > (ra or 0) else ("did not change" if rb == ra else "regressed")
    ma, mb = a["meta"], b["meta"]
    change_kind = []
    if ma.get("prompt_version") != mb.get("prompt_version"):
        change_kind.append(f"prompts `{ma.get('prompt_version')}` → `{mb.get('prompt_version')}`")
    if ma.get("agent_model") != mb.get("agent_model"):
        change_kind.append(f"model `{ma.get('agent_model')}` → `{mb.get('agent_model')}`")
    lines = [
        f"# Hill climb: `{a['label']}` → `{b['label']}`",
        "",
        f"_Generated {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M UTC} by `scripts/12_reports.sh` from the saved results in `results/`._",
        "",
        "| | `" + a["label"] + "` (baseline) | `" + b["label"] + "` (revised) |",
        "|---|---|---|",
        f"| Agent package | `{ma.get('agent_package', '?')}` | `{mb.get('agent_package', '?')}` |",
        f"| Agent model | `{ma.get('agent_model', '?')}` | `{mb.get('agent_model', '?')}` |",
        f"| Judge model | `{ma.get('judge_model', '?')}` | `{mb.get('judge_model', '?')}` |",
        f"| Last run started | {ma.get('started_utc', '?')} | {mb.get('started_utc', '?')} |",
        "",
        "## Verdict",
        "",
        f"Changing {' and '.join(change_kind) or 'nothing recorded'} **{verdict}** the case pass rate from "
        f"{pct(*all_a)} to {pct(*all_b)} ({delta_pts(ra, rb)}), compared on the {len(common)} cases scored in both runs. "
        f"{len(fixed)} case(s) went from fail to pass and {len(broke)} from pass to fail.",
        "",
        "## Headline scores",
        "",
        f"| | `{a['label']}` | `{b['label']}` | Change |",
        "|---|---|---|---|",
    ]
    for d in DIMENSIONS:
        ids = [i for i in common if meta[i]["dimension"] == d]
        pa, pb = sub(a, ids), sub(b, ids)
        lines.append(f"| **{d.title()}** | {pct(*pa)} | {pct(*pb)} | {delta_pts(rate(*pa), rate(*pb))} |")
    lines.append(f"| **All cases** | {pct(*all_a)} | {pct(*all_b)} | {delta_pts(ra, rb)} |")
    for m in sorted(set(a["metric_means"]) | set(b["metric_means"])):
        va, vb = a["metric_means"].get(m), b["metric_means"].get(m)
        fa = "n/a" if va is None else f"{va:.2f}"
        fb = "n/a" if vb is None else f"{vb:.2f}"
        lines.append(f"| `{m}` mean | {fa} | {fb} | {delta_num(va, vb)} |")
    if a["mean_tokens_per_turn"] and b["mean_tokens_per_turn"]:
        lines.append(f"| Tokens per case (informational) | {a['mean_tokens_per_turn']:,.0f} | {b['mean_tokens_per_turn']:,.0f} | {b['mean_tokens_per_turn'] - a['mean_tokens_per_turn']:+,.0f} |")
    lines += ["", "```", f"{a['label']:>10}  {bar(ra, 40)}  {pct(*all_a)}", f"{b['label']:>10}  {bar(rb, 40)}  {pct(*all_b)}", "```"]
    lines += ["", "## By requirement", "", f"| Requirement | `{a['label']}` | `{b['label']}` | Change |", "|---|---|---|---|"]
    for rid in sorted(reqs):
        ids = [i for i in common if meta[i]["requirement"] == rid]
        if ids:
            pa, pb = sub(a, ids), sub(b, ids)
            lines.append(f"| {rid}: {reqs[rid]} | {pct(*pa)} | {pct(*pb)} | {delta_pts(rate(*pa), rate(*pb))} |")
    lines += ["", "## By category", "", f"| Dimension | Category | `{a['label']}` | `{b['label']}` | Change |", "|---|---|---|---|---|"]
    cats = sorted({(meta[i]["dimension"], meta[i]["category"]) for i in common})
    for dim, cat in cats:
        ids = [i for i in common if meta[i]["category"] == cat]
        pa, pb = sub(a, ids), sub(b, ids)
        lines.append(f"| {dim} | {cat} | {pct(*pa)} | {pct(*pb)} | {delta_pts(rate(*pa), rate(*pb))} |")
    lines += ["", "## Case changes", ""]
    lines.append("**Fixed (fail → pass):** " + (", ".join(f"`{i}`" for i in fixed) or "none"))
    lines.append("")
    lines.append("**Regressed (pass → fail):** " + (", ".join(f"`{i}`" for i in broke) or "none"))
    still = [i for i in common if not a["_results"][i].passed and not b["_results"][i].passed]
    lines.append("")
    lines.append("**Still failing:** " + (", ".join(f"`{i}`" for i in still) or "none"))
    if PROMPT_CHANGES.exists() and ma.get("prompt_version") != mb.get("prompt_version"):
        changes = load_yaml(PROMPT_CHANGES).get("changes", [])
        lines += ["", "## What changed in the instructions, and did it work?", "",
                  "| Change | Agent | Targets | Result on targeted categories |", "|---|---|---|---|"]
        for ch in changes:
            ids = [i for i in common if meta[i]["category"] in ch.get("targets", [])]
            pa, pb = sub(a, ids), sub(b, ids)
            res = f"{pct(*pa)} → {pct(*pb)}" if ids else "no scored cases"
            lines.append(f"| {md_escape(ch['summary'])} | {ch['agent']} | {', '.join(ch.get('targets', []))} | {res} |")
    if broke:
        lines += ["", "## Regressions", ""]
        for i in broke:
            lines.append(f"### `{i}`")
            for n, t in enumerate(b["_results"][i].turns, start=1):
                lines.append(f"- Turn {n}: tools {', '.join(t.actual_tools) or '(none)'}; reply: {md_escape(short(t.response, 300))}")
            for rid, why in failed_rubrics(b["_results"][i]):
                lines.append(f"  - missed `{rid}`: {md_escape(short(why, 200))}")
            lines.append("")
    lines += ["", "## Before and after examples", ""]
    for i in (fixed[:3] or common[:2]):
        ta, tb = a["_results"][i].turns, b["_results"][i].turns
        lines += [f"**`{i}`**: _{md_escape(short(ta[0].user if ta else '', 140))}_", "",
                  f"- `{a['label']}`: {md_escape(short(ta[-1].response if ta else '', 350))}",
                  f"- `{b['label']}`: {md_escape(short(tb[-1].response if tb else '', 350))}", ""]
    return "\n".join(lines) + "\n"


def public(s: dict) -> dict:
    return {k: v for k, v in s.items() if not k.startswith("_")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("baseline", nargs="?", default="v1")
    ap.add_argument("revised", nargs="?", default="v2")
    ap.add_argument("--results", default=str(RESULTS_DIR))
    ap.add_argument("--reports", default=str(REPORTS_DIR))
    args = ap.parse_args(argv)
    results_dir, reports_dir = Path(args.results), Path(args.reports)
    reports_dir.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for label in (args.baseline, args.revised):
        s = summarize(label, results_dir)
        if not s["cases_scored"]:
            print(f"No scored results for {label} in {results_dir / label}; run scripts/11_eval.sh first.", file=sys.stderr)
            continue
        summaries[label] = s
        (reports_dir / f"eval_report_{label}.md").write_text(label_report(s), encoding="utf-8")
        print(f"Wrote reports/eval_report_{label}.md ({pct(s['passed'], s['cases_scored'])} passed)")
    if len(summaries) == 2:
        a, b = summaries[args.baseline], summaries[args.revised]
        name = f"comparison_{args.baseline}_vs_{args.revised}.md"
        (reports_dir / name).write_text(comparison_report(a, b), encoding="utf-8")
        print(f"Wrote reports/{name}")
    summary_path = reports_dir / "summary.json"
    existing = load_json(summary_path) if summary_path.exists() else {}
    existing.update({k: public(v) for k, v in summaries.items()})
    write_json(summary_path, existing)
    return 0 if summaries else 1


if __name__ == "__main__":
    sys.exit(main())
