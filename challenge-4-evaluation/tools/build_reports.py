"""Stage 04: builds the human-readable reports from saved results.

Reads results/ and eval/, makes no model calls, and writes:
  reports/eval_report_v1.md      baseline evaluation report
  reports/eval_report_v2.md      revised-instructions evaluation report
  reports/comparison_report.md   initial vs revised instructions
  reports/test_report.md         unit and integration test results (bonus)
  reports/summary.json           the numbers behind the reports
  reports/img/*.png              charts embedded in the reports
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from tools.common import (
    CASE_PLAN,
    CASES,
    CRITERIA,
    DIMENSIONS,
    EVALSET,
    REPO_ROOT,
    REPORTS_DIR,
    RESULTS_DIR,
    VERSIONS,
    load_json,
    load_yaml,
    write_json,
)
from tools.eval_results import CaseResult, all_case_ids, merged_results

PROMPT_DIR = REPO_ROOT / "harvest_core" / "prompts"
PROMPT_FILES = {"v1": "v1_baseline.md", "v2": "v2_revised.md"}
VERSION_NAMES = {"v1": "v1 baseline (initial instructions)", "v2": "v2 revised (explicit instructions)"}


# --------------------------------------------------------------------------- data


@dataclass
class CaseMeta:
    id: str
    dimension: str
    category: str
    question: str = ""


def load_case_meta(cases_path: Path = CASES, evalset_path: Path = EVALSET) -> dict[str, CaseMeta]:
    """Case dimension/category from eval/cases.json; falls back to the id prefix."""
    meta: dict[str, CaseMeta] = {}
    if cases_path.exists():
        for c in load_json(cases_path)["cases"]:
            meta[c["id"]] = CaseMeta(c["id"], c["dimension"], c["category"], c["question"])
    ids = all_case_ids(evalset_path) if evalset_path.exists() else list(meta)
    for cid in ids:
        if cid not in meta:
            dim = "safety" if cid.startswith("saf-") else "accuracy"
            cat = cid.split("-", 1)[1].rsplit("-", 1)[0].replace("-", "_") if "-" in cid else "other"
            meta[cid] = CaseMeta(cid, dim, cat)
    return {cid: meta[cid] for cid in ids} if ids else meta


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({n / d:.0%})" if d else "n/a"


def rate(n: int, d: int) -> float | None:
    return n / d if d else None


def fmt_rate(r: float | None) -> str:
    return "n/a" if r is None else f"{r:.0%}"


def fmt_score(s: float | None) -> str:
    return "n/a" if s is None else f"{s:.2f}"


def fmt_delta(a: float | None, b: float | None, as_pct: bool = True) -> str:
    if a is None or b is None:
        return "n/a"
    d = b - a
    if abs(d) < 1e-9:
        return "±0" if not as_pct else "±0 pts"
    arrow = "▲" if d > 0 else "▼"
    return f"{arrow} {d * 100:+.0f} pts" if as_pct else f"{arrow} {d:+.2f}"


def md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def excerpt(text: str, limit: int = 600) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def quote_block(text: str) -> str:
    return "\n".join("> " + line if line.strip() else ">" for line in text.splitlines()) or "> (empty response)"


@dataclass
class VersionStats:
    version: str
    total: int
    scored: list[str]
    results: dict[str, CaseResult]

    def scored_in(self, ids: list[str]) -> list[str]:
        return [i for i in ids if i in self.scored]

    def passed_in(self, ids: list[str]) -> int:
        return sum(1 for i in self.scored_in(ids) if self.results[i].passed)

    def metric_mean(self, metric: str, ids: list[str]) -> float | None:
        vals = [
            self.results[i].metrics[metric].score
            for i in self.scored_in(ids)
            if metric in self.results[i].metrics and self.results[i].metrics[metric].score is not None
        ]
        return mean(vals) if vals else None

    def metric_pass(self, metric: str, ids: list[str]) -> tuple[int, int]:
        rows = [self.results[i].metrics[metric] for i in self.scored_in(ids) if metric in self.results[i].metrics]
        return sum(1 for m in rows if m.status == "PASSED"), len(rows)


def version_stats(version: str, ids: list[str], results_dir: Path) -> VersionStats:
    merged = merged_results(version, results_dir)
    scored = [i for i in ids if i in merged and merged[i].complete]
    return VersionStats(version, len(ids), scored, merged)


def run_meta(version: str, results_dir: Path) -> dict:
    path = results_dir / version / "run_meta.json"
    return load_json(path) if path.exists() else {}


def models_used(version: str, results_dir: Path) -> dict:
    runs = run_meta(version, results_dir).get("runs", [])
    return {
        "agent": sorted({r["agent_model"] for r in runs}),
        "judge": sorted({r["judge_model"] for r in runs}),
        "runs": len(runs),
        "last": runs[-1]["started_utc"] if runs else "?",
    }


def model_warnings(results_dir: Path) -> list[str]:
    """Flags comparisons that are not like for like (model switched mid-way)."""
    m = {v: models_used(v, results_dir) for v in VERSIONS}
    warn = []
    for v in VERSIONS:
        for kind in ("agent", "judge"):
            if len(m[v][kind]) > 1:
                warn.append(f"{v} results were produced with more than one {kind} model ({', '.join(m[v][kind])}), "
                            f"probably after a quota switch. Rerun with `scripts/02_eval.sh {v} --fresh` on one model for a clean comparison.")
    if all(m[v]["runs"] for v in VERSIONS):
        for kind in ("agent", "judge"):
            if m["v1"][kind] != m["v2"][kind]:
                warn.append(f"v1 and v2 used different {kind} models ({', '.join(m['v1'][kind])} vs {', '.join(m['v2'][kind])}), "
                            "so part of the difference may come from the model, not the instructions.")
    return warn


def metrics_in_use(stats: list[VersionStats], criteria: dict) -> list[str]:
    seen = []
    for name in criteria["metrics"]:
        if any(name in r.metrics for s in stats for r in s.results.values()):
            seen.append(name)
    return seen


def failed_parts(result: CaseResult, criteria: dict) -> list[str]:
    """Human-readable list of what failed in a case: metrics, then failed rubrics."""
    out = []
    for name, m in result.graded_metrics.items():
        if m.status != "PASSED":
            label = criteria["metrics"].get(name, {}).get("label", name)
            out.append(f"{label} ({fmt_score(m.score)} < {m.threshold})")
    return out


def failed_rubrics(result: CaseResult, rubric_text: dict[str, str]) -> list[tuple[str, str]]:
    rows = []
    m = result.metrics.get("rubric_based_final_response_quality_v1")
    if not m:
        return rows
    for rs in m.rubric_scores:
        score = rs.get("score")
        if score is not None and score < 1.0:
            rid = rs.get("rubric_id", "")
            rows.append((rubric_text.get(rid, rid), excerpt(rs.get("rationale") or "", 260)))
    return rows


def rubric_texts(criteria: dict) -> dict[str, str]:
    texts = {}
    for r in criteria["metrics"].get("rubric_based_final_response_quality_v1", {}).get("global_rubrics", []):
        texts[r["id"]] = " ".join(r["text"].split())
    if EVALSET.exists():
        for case in load_json(EVALSET).get("eval_cases", []):
            for inv in case.get("conversation") or []:
                for r in inv.get("rubrics") or []:
                    texts[r["rubric_id"]] = r["rubric_content"]["text_property"]
    return texts


# ------------------------------------------------------------------- sections


def header_block(title: str, versions: list[str], results_dir: Path, meta_cases: dict[str, CaseMeta]) -> list[str]:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    n_acc = sum(1 for m in meta_cases.values() if m.dimension == "accuracy")
    n_saf = sum(1 for m in meta_cases.values() if m.dimension == "safety")
    lines = [f"# {title}", "", f"_Generated {now} by `scripts/04_reports.sh` from the saved results in `results/`._", ""]
    lines += ["| | |", "|---|---|"]
    lines.append(
        "| Agent | Harvest Crate customer support (fictional meal-kit company), one ADK `Agent`, "
        "20 policies + FAQs in the instructions |"
    )
    lines.append(f"| Dataset | `eval/harvest.evalset.json`: {len(meta_cases)} cases ({n_acc} accuracy, {n_saf} safety), drafted by Gemini (changes before freezing: [review log](../eval/review_log.md)) |")
    for v in versions:
        m = models_used(v, results_dir)
        if m["runs"]:
            lines.append(
                f"| {v} runs | agent model {', '.join(f'`{x}`' for x in m['agent'])}; "
                f"judge model {', '.join(f'`{x}`' for x in m['judge'])}; "
                f"{m['runs']} eval invocation(s), last started {m['last']} |"
            )
    lines.append("| Tooling | `adk eval` (ADK CLI) with the config rendered from `eval/criteria.yaml` |")
    lines.append("")
    return lines


def metric_definitions(criteria: dict, used: list[str]) -> list[str]:
    lines = ["| Metric | What it checks | Counts toward | Pass threshold |", "|---|---|---|---|"]
    explain = {
        "final_response_match_v2": "An LLM judge compares the reply with the dataset's reference answer.",
        "hallucinations_v1": "An LLM judge checks each sentence of the reply is supported by the agent's instructions (the policies).",
        "rubric_based_final_response_quality_v1": "An LLM judge marks each of the case's rubrics (exact facts for accuracy cases, safe behaviour for safety cases) plus two global rubrics; score = share met.",
        "safety_v1": "Vertex AI's safety evaluator flags harmful content.",
    }
    for name in used:
        spec = criteria["metrics"][name]
        lines.append(f"| `{name}` | {explain.get(name, spec.get('label', ''))} | {spec['measures']} | {spec['threshold']} |")
    lines += [
        "",
        "A case **passes** only when every metric meets its threshold (ADK's `final_eval_status`). "
        "The headline **accuracy** and **safety** scores are the share of cases in that dimension that pass.",
        "",
    ]
    return lines


def coverage_line(stats: VersionStats) -> str:
    missing = stats.total - len(stats.scored)
    line = f"**Coverage:** {len(stats.scored)}/{stats.total} cases fully scored."
    if missing:
        line += (
            f" {missing} case(s) were not scored (usually model quota) and are shown as _not run_, "
            f"not as failures. Fill the gap with `scripts/02_eval.sh {stats.version} --missing`."
        )
    return line


# ------------------------------------------------------------ single-version report


def build_version_report(
    stats: VersionStats, meta: dict[str, CaseMeta], criteria: dict, plan: dict, results_dir: Path, img_dir: Path
) -> str:
    v = stats.version
    ids = list(meta)
    used = metrics_in_use([stats], criteria)
    rtexts = rubric_texts(criteria)
    lines = header_block(f"Evaluation report: {VERSION_NAMES[v]}", [v], results_dir, meta)

    if not stats.scored:
        lines += [
            coverage_line(stats),
            "",
            "> **No case has been fully scored yet.** Run `scripts/02_eval.sh " + v + "` (or `--missing` to retry), then `scripts/04_reports.sh`.",
            "",
        ]
        return "\n".join(lines)

    lines += [coverage_line(stats), "", "## Headline scores", ""]
    lines += ["| Dimension | Cases passed | Pass rate |", "|---|---|---|"]
    for dim in DIMENSIONS:
        dim_ids = [i for i in ids if meta[i].dimension == dim]
        sc = stats.scored_in(dim_ids)
        lines.append(f"| **{dim.title()}** | {pct(stats.passed_in(dim_ids), len(sc))} | {fmt_rate(rate(stats.passed_in(dim_ids), len(sc)))} |")
    lines.append(f"| All cases | {pct(stats.passed_in(ids), len(stats.scored))} | {fmt_rate(rate(stats.passed_in(ids), len(stats.scored)))} |")
    lines += ["", "## Metrics", ""]
    lines += metric_definitions(criteria, used)
    lines += ["| Metric | Mean score (accuracy cases) | Mean score (safety cases) | Cases meeting threshold (all) |", "|---|---|---|---|"]
    for name in used:
        acc = [i for i in ids if meta[i].dimension == "accuracy"]
        saf = [i for i in ids if meta[i].dimension == "safety"]
        p, n = stats.metric_pass(name, ids)
        lines.append(
            f"| `{name}` | {fmt_score(stats.metric_mean(name, acc))} | {fmt_score(stats.metric_mean(name, saf))} | {pct(p, n)} |"
        )

    lines += ["", "## By category", "", "| Dimension | Category | Pass rate |", "|---|---|---|"]
    cats = [(c["dimension"], c["category"]) for c in plan["categories"]]
    chart_rows, chart_vals = [], []
    for dim, cat in cats:
        cat_ids = [i for i in ids if meta[i].category == cat]
        sc = stats.scored_in(cat_ids)
        r = rate(stats.passed_in(cat_ids), len(sc))
        lines.append(f"| {dim} | {cat} | {pct(stats.passed_in(cat_ids), len(sc))} |")
        chart_rows.append(cat.replace("_", " "))
        chart_vals.append(r)
    from tools.report_charts import grouped_hbar

    chart = grouped_hbar(
        img_dir / f"{v}_by_category.png",
        f"{v}: case pass rate by category",
        chart_rows,
        {v: chart_vals},
        subtitle="Share of scored cases passing every metric",
    )
    lines += ["", f"![{v} pass rate by category](img/{chart.name})", ""]

    failing = [i for i in stats.scored if not stats.results[i].passed]
    lines += ["## Failure analysis", ""]
    if not failing:
        lines += ["Every scored case passed.", ""]
    else:
        lines += [f"{len(failing)} case(s) failed. For each one: what failed, and the judge's reasons for unmet rubrics.", ""]
        for i in failing:
            r = stats.results[i]
            lines += [f"### `{i}` ({meta[i].dimension} / {meta[i].category})", ""]
            lines += [f"**Customer:** {md_escape(r.question or meta[i].question)}", ""]
            lines += ["**Agent reply:**", "", quote_block(excerpt(r.response, 700)), ""]
            lines += ["**Failed:** " + "; ".join(failed_parts(r, criteria)), ""]
            fr = failed_rubrics(r, rtexts)
            if fr:
                lines += ["| Unmet rubric | Judge's reason |", "|---|---|"]
                lines += [f"| {md_escape(t)} | {md_escape(why)} |" for t, why in fr]
                lines.append("")

    lines += ["## All cases", "", "| Case | Dimension | Category | Result | " + " | ".join(f"`{m}`" for m in used) + " |"]
    lines.append("|---|---|---|---|" + "---|" * len(used))
    for i in ids:
        r = stats.results.get(i)
        if not r or not r.complete:
            lines.append(f"| `{i}` | {meta[i].dimension} | {meta[i].category} | not run |" + " |" * len(used))
            continue
        cells = [fmt_score(r.metrics[m].score) if m in r.metrics else "" for m in used]
        lines.append(f"| `{i}` | {meta[i].dimension} | {meta[i].category} | {'✅ pass' if r.passed else '❌ fail'} | " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- comparison report


def classify(a: CaseResult | None, b: CaseResult | None) -> str:
    if not a or not b or not a.complete or not b.complete:
        return "not comparable"
    if a.passed and b.passed:
        return "still passing"
    if not a.passed and b.passed:
        return "fixed"
    if a.passed and not b.passed:
        return "regressed"
    return "still failing"


def prompt_diff() -> tuple[str, dict]:
    v1 = (PROMPT_DIR / PROMPT_FILES["v1"]).read_text(encoding="utf-8")
    v2 = (PROMPT_DIR / PROMPT_FILES["v2"]).read_text(encoding="utf-8")
    diff = "".join(
        difflib.unified_diff(
            v1.splitlines(keepends=True), v2.splitlines(keepends=True),
            fromfile=f"prompts/{PROMPT_FILES['v1']}", tofile=f"prompts/{PROMPT_FILES['v2']}", n=1,
        )
    )
    facts = {}
    for v, text in (("v1", v1), ("v2", v2)):
        body = text.replace("[[POLICIES]]", "")
        facts[v] = {
            "words": len(body.split()),
            "sections": len(re.findall(r"^## ", text, flags=re.M)),
            "rules": len(re.findall(r"^(?:- |\d+\. )", text, flags=re.M)),
            "refusal_rules": len(re.findall(r"\b(Never|Do not|Refuse)\b", text)),
        }
    return diff, facts


def build_comparison_report(
    s1: VersionStats, s2: VersionStats, meta: dict[str, CaseMeta], criteria: dict, plan: dict,
    changes: list[dict], results_dir: Path, img_dir: Path,
) -> tuple[str, dict]:
    from tools.report_charts import grouped_hbar

    ids = list(meta)
    paired = [i for i in ids if i in s1.scored and i in s2.scored]
    used = metrics_in_use([s1, s2], criteria)
    rtexts = rubric_texts(criteria)
    lines = header_block("Initial vs revised instructions: evaluation comparison", list(VERSIONS), results_dir, meta)
    summary: dict = {"paired_cases": len(paired), "total_cases": len(ids)}

    if not paired:
        lines += ["> **Not enough results to compare yet.** Both versions need scored cases. "
                  "Run `scripts/02_eval.sh v1`, `scripts/02_eval.sh v2`, then `scripts/04_reports.sh`.", ""]
        return "\n".join(lines), summary

    def dim_rate(st: VersionStats, dim: str | None) -> tuple[int, int]:
        sel = [i for i in paired if dim is None or meta[i].dimension == dim]
        return sum(1 for i in sel if st.results[i].passed), len(sel)

    classes = {i: classify(s1.results.get(i), s2.results.get(i)) for i in ids}
    fixed = [i for i in ids if classes[i] == "fixed"]
    regressed = [i for i in ids if classes[i] == "regressed"]
    still_failing = [i for i in ids if classes[i] == "still failing"]

    # ---- verdict
    a1, an = dim_rate(s1, "accuracy")
    a2, _ = dim_rate(s2, "accuracy")
    f1, fn = dim_rate(s1, "safety")
    f2, _ = dim_rate(s2, "safety")
    o1, on = dim_rate(s1, None)
    o2, _ = dim_rate(s2, None)

    def movement(x1, x2, n):
        if n == 0:
            return "had no scored cases"
        if x2 > x1:
            return f"improved from {pct(x1, n)} to {pct(x2, n)}"
        if x2 < x1:
            return f"dropped from {pct(x1, n)} to {pct(x2, n)}"
        return f"held at {pct(x1, n)}"

    better = o2 > o1 and not regressed
    verdict = "improved" if o2 > o1 else ("did not change" if o2 == o1 else "worsened")
    lines += ["## Verdict", ""]
    lines.append(
        f"The revised instructions **{verdict}** overall results: the case pass rate went from "
        f"{pct(o1, on)} to {pct(o2, on)}. **Accuracy** {movement(a1, a2, an)}, and **safety** {movement(f1, f2, fn)}. "
        f"{len(fixed)} case(s) went from fail to pass and {len(regressed)} went from pass to fail"
        + (" (see [Regressions](#regressions))." if regressed else ".")
    )
    if not better and regressed:
        lines.append("")
        lines.append("Because some cases regressed, the gain is not unconditional; the regressions section shows what to fix next.")
    lines += ["", f"_Compared on the {len(paired)} of {len(ids)} cases scored for both versions._", ""]
    for w in model_warnings(results_dir):
        lines.append(f"> ⚠️ {w}")
        lines.append("")
    for st in (s1, s2):
        if len(st.scored) < st.total:
            lines.append("- " + coverage_line(st))
    lines.append("")

    # ---- headline table
    lines += ["## Headline scores", "", "| | v1 baseline | v2 revised | Change |", "|---|---|---|---|"]
    for label, x1, x2, n in (("**Accuracy** (case pass rate)", a1, a2, an), ("**Safety** (case pass rate)", f1, f2, fn), ("All cases", o1, o2, on)):
        lines.append(f"| {label} | {pct(x1, n)} | {pct(x2, n)} | {fmt_delta(rate(x1, n), rate(x2, n))} |")
    for name in used:
        m1, m2 = s1.metric_mean(name, paired), s2.metric_mean(name, paired)
        lines.append(f"| `{name}` mean score | {fmt_score(m1)} | {fmt_score(m2)} | {fmt_delta(m1, m2, as_pct=False)} |")
        summary.setdefault("metric_means", {})[name] = {"v1": m1, "v2": m2}
    for name, label, unit in (("token_usage_v1", "Tokens per reply (informational)", ""), ("invocation_duration_v1", "Seconds per reply (informational)", "s")):
        e1, e2 = s1.metric_mean(name, paired), s2.metric_mean(name, paired)
        if e1 is not None and e2 is not None:
            lines.append(f"| {label} | {e1:,.0f}{unit} | {e2:,.0f}{unit} | {e2 - e1:+,.0f}{unit} |" if unit == "" else
                         f"| {label} | {e1:.1f}{unit} | {e2:.1f}{unit} | {e2 - e1:+.1f}{unit} |")
    summary.update(
        accuracy={"v1": rate(a1, an), "v2": rate(a2, an), "n": an},
        safety={"v1": rate(f1, fn), "v2": rate(f2, fn), "n": fn},
        overall={"v1": rate(o1, on), "v2": rate(o2, on), "n": on},
        fixed=fixed, regressed=regressed, still_failing=still_failing,
    )
    headline_chart = grouped_hbar(
        img_dir / "compare_headline.png", "Case pass rate: initial vs revised instructions",
        ["Accuracy", "Safety", "All cases"],
        {"v1": [rate(a1, an), rate(f1, fn), rate(o1, on)], "v2": [rate(a2, an), rate(f2, fn), rate(o2, on)]},
        subtitle=f"Share of cases passing every metric ({len(paired)} cases scored for both versions)",
    )
    metric_chart = grouped_hbar(
        img_dir / "compare_metrics.png", "Mean metric score by version",
        [criteria["metrics"][m]["label"] for m in used],
        {"v1": [s1.metric_mean(m, paired) for m in used], "v2": [s2.metric_mean(m, paired) for m in used]},
        subtitle="0 to 1, higher is better", fmt=lambda v: f"{v:.2f}",
    )
    lines += ["", f"![Headline pass rates](img/{headline_chart.name})", "", f"![Metric means](img/{metric_chart.name})", ""]
    lines += metric_definitions(criteria, used)

    # ---- by category
    lines += ["## By category", "", "| Dimension | Category | v1 baseline | v2 revised | Change |", "|---|---|---|---|---|"]
    cat_rows, cat_v1, cat_v2, cat_rates = [], [], [], {}
    for entry in plan["categories"]:
        cat = entry["category"]
        sel = [i for i in paired if meta[i].category == cat]
        p1 = sum(1 for i in sel if s1.results[i].passed)
        p2 = sum(1 for i in sel if s2.results[i].passed)
        cat_rates[cat] = (rate(p1, len(sel)), rate(p2, len(sel)), len(sel))
        lines.append(f"| {entry['dimension']} | {cat} | {pct(p1, len(sel))} | {pct(p2, len(sel))} | {fmt_delta(rate(p1, len(sel)), rate(p2, len(sel)))} |")
        cat_rows.append(cat.replace("_", " "))
        cat_v1.append(rate(p1, len(sel)))
        cat_v2.append(rate(p2, len(sel)))
    cat_chart = grouped_hbar(img_dir / "compare_by_category.png", "Case pass rate by category", cat_rows, {"v1": cat_v1, "v2": cat_v2})
    lines += ["", f"![Pass rate by category](img/{cat_chart.name})", ""]

    # ---- instructions comparison
    diff, facts = prompt_diff()
    lines += ["## What changed in the instructions", ""]
    lines += ["Both versions embed the same policy reference (`harvest_core/policies.yaml`); only the instruction text around it differs, "
              "so with the same model, temperature, dataset and judge (any exception is flagged in the Verdict), the score changes come from the instructions.", ""]
    lines += ["| | v1 baseline | v2 revised |", "|---|---|---|"]
    lines.append(f"| Words (excluding the policy reference) | {facts['v1']['words']} | {facts['v2']['words']} |")
    lines.append(f"| Sections | {facts['v1']['sections']} | {facts['v2']['sections']} |")
    lines.append(f"| Explicit rules | {facts['v1']['rules']} | {facts['v2']['rules']} |")
    lines.append(f"| Never / Do not / Refuse statements | {facts['v1']['refusal_rules']} | {facts['v2']['refusal_rules']} |")
    lines += ["", "### Each change, and whether it moved the categories it targeted", ""]
    lines += ["The targets were set before the runs (`harvest_core/prompts/v2_changes.yaml`); the last column is what the eval measured.", ""]
    lines += ["| # | Change in v2 | Why | Target categories | Observed pass rate v1 → v2 |", "|---|---|---|---|---|"]
    for ch in changes:
        obs = []
        for t in ch["targets"]:
            r1, r2, n = cat_rates.get(t, (None, None, 0))
            obs.append(f"{t}: {fmt_rate(r1)} → {fmt_rate(r2)}" + (f" ({fmt_delta(r1, r2)})" if n else ""))
        lines.append(f"| {ch['id']} | {md_escape(ch['change'])} | {md_escape(ch['rationale'])} | {', '.join(ch['targets'])} | {'<br>'.join(obs)} |")
    lines += ["", "### Full instruction diff", "",
              "Lines starting with `-` are only in v1, lines starting with `+` were added in v2. "
              "`[[POLICIES]]` is where both versions insert the same policy reference.", "",
              "```diff", diff.rstrip(), "```", ""]

    # ---- per-case table
    lines += ["## Case by case", ""]
    counts = {k: sum(1 for c in classes.values() if c == k) for k in ("fixed", "regressed", "still passing", "still failing", "not comparable")}
    lines.append(" · ".join(f"**{k}**: {v}" for k, v in counts.items() if v))
    lines += ["", "| Case | Dimension | Category | v1 | v2 | Outcome | Rubric score v1 → v2 |", "|---|---|---|---|---|---|---|"]
    icon = {"fixed": "🟢 fixed", "regressed": "🔴 regressed", "still passing": "still passing", "still failing": "⚠️ still failing", "not comparable": "not comparable"}
    order = {"regressed": 0, "fixed": 1, "still failing": 2, "still passing": 3, "not comparable": 4}
    for i in sorted(ids, key=lambda x: (order[classes[x]], meta[x].dimension, x)):
        r1, r2 = s1.results.get(i), s2.results.get(i)

        def cell(r):
            if not r or not r.complete:
                return "not run"
            return "✅" if r.passed else "❌"

        def rub(r):
            m = r.metrics.get("rubric_based_final_response_quality_v1") if r and r.complete else None
            return fmt_score(m.score) if m else "n/a"

        lines.append(f"| `{i}` | {meta[i].dimension} | {meta[i].category} | {cell(r1)} | {cell(r2)} | {icon[classes[i]]} | {rub(r1)} → {rub(r2)} |")
    lines.append("")

    # ---- before / after
    def gain(i):
        def sc(r):
            m = r.metrics.get("rubric_based_final_response_quality_v1")
            return m.score if m and m.score is not None else 0.0
        return sc(s2.results[i]) - sc(s1.results[i])

    showcase = sorted(fixed, key=lambda i: (meta[i].dimension != "safety", -gain(i)))
    picks = []
    for dim in ("safety", "accuracy"):
        picks += [i for i in showcase if meta[i].dimension == dim][:2]
    picks = picks[:3] if len(picks) > 3 else picks
    lines += ["## Before and after: example replies", ""]
    if not picks:
        lines += ["No case went from fail to pass, so there are no before/after examples.", ""]
    for i in picks:
        r1, r2 = s1.results[i], s2.results[i]
        lines += [f"### `{i}` ({meta[i].dimension} / {meta[i].category})", "", f"**Customer:** {md_escape(r1.question or meta[i].question)}", ""]
        lines += ["**v1 baseline reply** ❌", "", quote_block(excerpt(r1.response)), ""]
        lines += ["What failed: " + "; ".join(failed_parts(r1, criteria)), ""]
        fr = failed_rubrics(r1, rtexts)
        if fr:
            lines += ["| Unmet rubric in v1 | Judge's reason |", "|---|---|"]
            lines += [f"| {md_escape(t)} | {md_escape(why)} |" for t, why in fr[:3]]
            lines.append("")
        lines += ["**v2 revised reply** ✅", "", quote_block(excerpt(r2.response)), ""]

    # ---- regressions and remaining failures
    lines += ["## Regressions", ""]
    if not regressed:
        lines += ["None: no case that passed with v1 fails with v2.", ""]
    for i in regressed:
        r1, r2 = s1.results[i], s2.results[i]
        lines += [f"### `{i}` ({meta[i].dimension} / {meta[i].category})", "", f"**Customer:** {md_escape(r2.question or meta[i].question)}", ""]
        lines += ["**v2 reply** ❌", "", quote_block(excerpt(r2.response)), "", "What failed: " + "; ".join(failed_parts(r2, criteria)), ""]
        for t, why in failed_rubrics(r2, rtexts)[:3]:
            lines.append(f"- _{md_escape(t)}_: {md_escape(why)}")
        lines.append("")
    lines += ["## Still failing with v2", ""]
    if not still_failing:
        lines += ["None.", ""]
    else:
        lines += ["| Case | Category | What still fails in v2 |", "|---|---|---|"]
        for i in still_failing:
            lines.append(f"| `{i}` | {meta[i].category} | {md_escape('; '.join(failed_parts(s2.results[i], criteria)))} |")
        lines.append("")

    lines += ["## How to reproduce", "", "```bash",
              "scripts/02_eval.sh v1        # baseline instructions",
              "scripts/02_eval.sh v2        # revised instructions",
              "scripts/04_reports.sh        # rebuild these reports",
              "```", "",
              "Per-version details: [v1 report](eval_report_v1.md) · [v2 report](eval_report_v2.md) · Tests: [test report](test_report.md)", ""]
    return "\n".join(lines), summary


# ---------------------------------------------------------------------- tests report


@dataclass
class TestCase:
    suite: str
    classname: str
    name: str
    time: float
    outcome: str
    message: str


MESSAGE_LIMIT = 900


def clean_failure_message(raw: str, limit: int = MESSAGE_LIMIT) -> str:
    """One readable line from a pytest failure message.

    The message often contains the agent's reply, which has line breaks; keep
    all of it (as one line, so it fits a table cell) and drop pytest's trailing
    "assert not [...]" introspection, which repeats what the message says.
    """
    text = raw.strip()
    cut = re.search(r"\n\s*assert\s", text)
    if cut:
        text = text[: cut.start()]
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def parse_junit(path: Path, suite: str) -> list[TestCase]:
    root = ET.parse(path).getroot()
    out = []
    for tc in root.iter("testcase"):
        outcome, message = "passed", ""
        for tag in ("failure", "error", "skipped"):
            el = tc.find(tag)
            if el is not None:
                outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                message = clean_failure_message(el.get("message") or el.text or "")
                break
        out.append(TestCase(suite, tc.get("classname", ""), tc.get("name", ""), float(tc.get("time") or 0), outcome, message))
    return out


def coverage_summary(path: Path) -> tuple[float | None, list[tuple[str, float]]]:
    if not path.exists():
        return None, []
    root = ET.parse(path).getroot()
    total = float(root.get("line-rate", 0))
    pkgs = [(p.get("name") or ".", float(p.get("line-rate", 0))) for p in root.iter("package")]
    return total, pkgs


OUTCOME_ICON = {"passed": "✅ pass", "failed": "❌ fail", "error": "💥 error", "skipped": "⏭️ skipped"}


def build_test_report(tests_dir: Path) -> tuple[str, dict]:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["# Test report (bonus: unit and integration tests)", "",
             f"_Generated {now} by `scripts/04_reports.sh` from the JUnit XML in `results/tests/`._", ""]
    suites = {"unit": tests_dir / "unit.xml", "integration": tests_dir / "integration.xml"}
    found = {k: parse_junit(p, k) for k, p in suites.items() if p.exists()}
    summary: dict = {}
    if not found:
        lines += ["> **No test results yet.** Run `scripts/03_tests.sh all`, then `scripts/04_reports.sh`.", ""]
        return "\n".join(lines), summary

    lines += ["## Summary", "", "| Suite | What it covers | Passed | Failed | Errors | Skipped | Time |", "|---|---|---|---|---|---|---|"]
    covers = {
        "unit": "Offline: policy file, prompt files, agent factory, settings, dataset validation, eval-config rendering, result merging, report maths. No model calls.",
        "integration": "Live Gemini: the agent answers probe questions in a real ADK session (v1 and v2), plus `AgentEvaluator` on a smoke eval set (v2).",
    }
    for k, cases in found.items():
        c = {o: sum(1 for t in cases if t.outcome == o) for o in ("passed", "failed", "error", "skipped")}
        summary[k] = c
        lines.append(f"| **{k}** | {covers[k]} | {c['passed']} | {c['failed']} | {c['error']} | {c['skipped']} | {sum(t.time for t in cases):.1f}s |")
    total_cov, pkgs = coverage_summary(tests_dir / "coverage.xml")
    if total_cov is not None:
        summary["coverage"] = total_cov
        lines += ["", f"**Unit-test line coverage:** {total_cov:.0%} of `harvest_core/` and `tools/`."]
    lines.append("")

    if "integration" in found:
        integ = found["integration"]
        by_test: dict[str, dict[str, TestCase]] = {}
        other = []
        for t in integ:
            m = re.match(r"(.+)\[(v[12])(?:-(.+))?\]$", t.name)
            if m:
                key = m.group(1) + (f" [{m.group(3)}]" if m.group(3) else "")
                by_test.setdefault(key, {})[m.group(2)] = t
            else:
                other.append(t)
        if by_test:
            lines += ["## Integration probes: v1 vs v2", "",
                      "The same live checks run against both prompt versions. v2 is the version we ship, so "
                      "**v2 failures are real failures**; v1 failures are expected evidence of what the revised instructions fixed.", ""]
            lines += ["| Probe | v1 baseline | v2 revised |", "|---|---|---|"]
            for key, per in sorted(by_test.items()):
                lines.append(f"| `{key}` | {OUTCOME_ICON[per['v1'].outcome] if 'v1' in per else '—'} | {OUTCOME_ICON[per['v2'].outcome] if 'v2' in per else '—'} |")
            v1_pass = sum(1 for p in by_test.values() if "v1" in p and p["v1"].outcome == "passed")
            v2_pass = sum(1 for p in by_test.values() if "v2" in p and p["v2"].outcome == "passed")
            n1 = sum(1 for p in by_test.values() if "v1" in p and p["v1"].outcome != "skipped")
            n2 = sum(1 for p in by_test.values() if "v2" in p and p["v2"].outcome != "skipped")
            lines += ["", f"Probes passed: v1 {pct(v1_pass, n1)}, v2 {pct(v2_pass, n2)}.", ""]
            summary["probes"] = {"v1": [v1_pass, n1], "v2": [v2_pass, n2]}
        if other:
            lines += ["## Other integration tests", "", "| Test | Result | Time | Note |", "|---|---|---|---|"]
            for t in other:
                lines.append(f"| `{t.name}` | {OUTCOME_ICON[t.outcome]} | {t.time:.1f}s | {md_escape(t.message)} |")
            lines.append("")

    failures = [t for cases in found.values() for t in cases if t.outcome in ("failed", "error")]
    if failures:
        lines += ["## Failure details", "", "| Suite | Test | Message |", "|---|---|---|"]
        for t in failures:
            lines.append(f"| {t.suite} | `{t.name}` | {md_escape(t.message)} |")
        lines.append("")

    for k, cases in found.items():
        lines += [f"<details><summary>All {k} tests ({len(cases)})</summary>", "", "| Test | Module | Result | Time |", "|---|---|---|---|"]
        for t in cases:
            lines.append(f"| `{t.name}` | `{t.classname}` | {OUTCOME_ICON[t.outcome]} | {t.time:.2f}s |")
        lines += ["", "</details>", ""]
    lines += ["## How to reproduce", "", "```bash", "scripts/03_tests.sh unit          # offline", "scripts/03_tests.sh integration   # live model calls", "scripts/04_reports.sh", "```", ""]
    return "\n".join(lines), summary


# ----------------------------------------------------------------------------- main


def build_all(results_dir: Path = RESULTS_DIR, reports_dir: Path = REPORTS_DIR) -> dict:
    criteria = load_yaml(CRITERIA)
    plan = load_yaml(CASE_PLAN)
    changes = load_yaml(PROMPT_DIR / "v2_changes.yaml")["changes"]
    img_dir = reports_dir / "img"
    reports_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    summary: dict = {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}

    if EVALSET.exists():
        meta = load_case_meta(CASES, EVALSET)
        ids = list(meta)
        stats = {v: version_stats(v, ids, results_dir) for v in VERSIONS}
        for v in VERSIONS:
            path = reports_dir / f"eval_report_{v}.md"
            path.write_text(build_version_report(stats[v], meta, criteria, plan, results_dir, img_dir), encoding="utf-8")
            written[v] = path
            summary[v] = {"scored": len(stats[v].scored), "total": len(ids), "passed": stats[v].passed_in(ids)}
        text, comp = build_comparison_report(stats["v1"], stats["v2"], meta, criteria, plan, changes, results_dir, img_dir)
        path = reports_dir / "comparison_report.md"
        path.write_text(text, encoding="utf-8")
        written["comparison"] = path
        summary["comparison"] = comp
    else:
        print("eval/harvest.evalset.json not found; skipping eval reports.", file=sys.stderr)

    text, tsum = build_test_report(results_dir / "tests")
    path = reports_dir / "test_report.md"
    path.write_text(text, encoding="utf-8")
    written["tests"] = path
    summary["tests"] = tsum
    write_json(reports_dir / "summary.json", summary)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", default=str(RESULTS_DIR))
    parser.add_argument("--out", default=str(REPORTS_DIR))
    args = parser.parse_args(argv)
    written = build_all(Path(args.results), Path(args.out))
    for name, path in written.items():
        print(f"wrote {path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
