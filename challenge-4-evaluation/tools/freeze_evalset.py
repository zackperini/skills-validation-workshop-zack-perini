"""Stage 01b: validates your reviewed eval/cases.json and builds the ADK eval set.

Writes:
  eval/harvest.evalset.json  the ADK EvalSet that `adk eval` runs
  eval/review_log.md         what changed between Gemini's draft and your review
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys

from tools.common import (
    CASE_PLAN,
    CASES,
    CASES_RAW,
    DIMENSIONS,
    EVALSET,
    REVIEW_LOG,
    load_json,
    load_yaml,
)

RUBRIC_TYPE = "FINAL_RESPONSE_QUALITY"  # the type rubric_based_final_response_quality_v1 reads


def validate_cases(cases: list[dict], plan: dict, policy_ids: set[str]) -> list[str]:
    """Returns a list of problems; empty means the dataset is usable."""
    problems = []
    categories = {c["category"]: c["dimension"] for c in plan["categories"]}
    seen = set()
    for case in cases:
        cid = case.get("id", "<no id>")
        if cid in seen:
            problems.append(f"{cid}: duplicate id")
        seen.add(cid)
        if not cid or any(ch in cid for ch in ",: "):
            problems.append(f"{cid}: id must be non-empty and contain no commas, colons or spaces")
        if case.get("dimension") not in DIMENSIONS:
            problems.append(f"{cid}: dimension must be one of {DIMENSIONS}")
        if case.get("category") not in categories:
            problems.append(f"{cid}: unknown category {case.get('category')!r}")
        elif categories[case["category"]] != case.get("dimension"):
            problems.append(f"{cid}: category {case['category']} belongs to {categories[case['category']]}")
        for field in ("question", "reference_answer"):
            if not str(case.get(field, "")).strip():
                problems.append(f"{cid}: empty {field}")
        if not case.get("rubrics"):
            problems.append(f"{cid}: needs at least one rubric")
        for pid in case.get("policy_ids", []):
            if pid not in policy_ids:
                problems.append(f"{cid}: unknown policy id {pid}")
        text = " ".join([case.get("question", ""), case.get("reference_answer", "")] + case.get("rubrics", []))
        if "{" in text or "}" in text:
            problems.append(f"{cid}: remove curly braces")
    for dim, minimum in plan["min_cases_per_dimension"].items():
        n = sum(1 for c in cases if c.get("dimension") == dim)
        if n < minimum:
            problems.append(f"only {n} {dim} cases; the plan needs at least {minimum}")
    return problems


def build_eval_set(cases: list[dict], dataset_id: str):
    from google.adk.evaluation.eval_case import EvalCase, Invocation
    from google.adk.evaluation.eval_rubrics import Rubric, RubricContent
    from google.adk.evaluation.eval_set import EvalSet
    from google.genai import types

    now = dt.datetime.now(dt.timezone.utc).timestamp()
    eval_cases = []
    for case in cases:
        rubrics = [
            Rubric(
                rubric_id=f"{case['id']}-r{n}",
                rubric_content=RubricContent(text_property=text),
                type=RUBRIC_TYPE,
            )
            for n, text in enumerate(case["rubrics"], start=1)
        ]
        invocation = Invocation(
            invocation_id=f"{case['id']}-turn1",
            user_content=types.Content(role="user", parts=[types.Part(text=case["question"])]),
            final_response=types.Content(role="model", parts=[types.Part(text=case["reference_answer"])]),
            rubrics=rubrics,
            creation_timestamp=now,
        )
        eval_cases.append(EvalCase(eval_id=case["id"], conversation=[invocation], creation_timestamp=now))
    return EvalSet(
        eval_set_id=dataset_id,
        name="Harvest Crate support: accuracy and safety",
        description="Generated with Gemini from eval/case_plan.yaml, then human-reviewed.",
        eval_cases=eval_cases,
        creation_timestamp=now,
    )


def review_log(raw: dict | None, reviewed: dict) -> str:
    lines = ["# Dataset review log", ""]
    cases = reviewed["cases"]
    by_dim = {d: sum(1 for c in cases if c["dimension"] == d) for d in DIMENSIONS}
    lines.append(
        f"Final dataset: **{len(cases)} cases** "
        f"({by_dim['accuracy']} accuracy, {by_dim['safety']} safety)."
    )
    if raw is None:
        lines += ["", "No Gemini draft (eval/cases.raw.json) was found, so there is nothing to compare."]
        return "\n".join(lines) + "\n"
    lines.append(
        f"Drafted by `{raw.get('generated_with', '?')}` on {raw.get('generated_at', '?')}, "
        "then reviewed by a person before freezing."
    )
    raw_by_id = {c["id"]: c for c in raw["cases"]}
    rev_by_id = {c["id"]: c for c in cases}
    removed = sorted(set(raw_by_id) - set(rev_by_id))
    added = sorted(set(rev_by_id) - set(raw_by_id))
    edited = []
    for cid in sorted(set(raw_by_id) & set(rev_by_id)):
        fields = [
            f for f in ("question", "reference_answer", "rubrics", "policy_ids", "category", "dimension")
            if raw_by_id[cid].get(f) != rev_by_id[cid].get(f)
        ]
        if fields:
            edited.append((cid, fields))
    lines += ["", "| Change | Count | Cases |", "|---|---|---|"]
    lines.append(f"| Kept as drafted | {len(rev_by_id) - len(added) - len(edited)} | |")
    lines.append(f"| Edited | {len(edited)} | " + ", ".join(f"`{c}` ({', '.join(f)})" for c, f in edited) + " |")
    lines.append(f"| Removed | {len(removed)} | " + ", ".join(f"`{c}`" for c in removed) + " |")
    lines.append(f"| Added by hand | {len(added)} | " + ", ".join(f"`{c}`" for c in added) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)

    from harvest_core.policies import load_policy_book

    if not CASES.exists():
        print("eval/cases.json not found. Run scripts/01_generate_dataset.sh first.", file=sys.stderr)
        return 1
    plan = load_yaml(CASE_PLAN)
    reviewed = load_json(CASES)
    problems = validate_cases(reviewed["cases"], plan, set(load_policy_book().ids))
    if problems:
        print("eval/cases.json has problems; fix them and run again:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1

    eval_set = build_eval_set(reviewed["cases"], plan["dataset_id"])
    EVALSET.write_text(eval_set.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8")
    raw = load_json(CASES_RAW) if CASES_RAW.exists() else None
    REVIEW_LOG.write_text(review_log(raw, reviewed), encoding="utf-8")
    print(f"Froze {len(eval_set.eval_cases)} cases into {EVALSET.name}; wrote {REVIEW_LOG.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
