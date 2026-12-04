"""Validates eval/cases.yaml and builds the ADK eval set for `adk eval`.

  python -m tools.build_evalset            validate + write eval/ads_storm_response.evalset.json
  python -m tools.build_evalset --check    validate only

Each turn becomes one ADK Invocation with:
  * the expected hub-level tool calls (scored by tool_trajectory_avg_score),
  * FINAL_RESPONSE_QUALITY rubrics (rubric_based_final_response_quality_v1),
  * TOOL_USE_QUALITY rubrics (rubric_based_tool_use_quality_v1).
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys

from tools.common import CASES, DIMENSIONS, EVALSET, load_yaml

HUB_TOOLS = {
    "road_status_agent", "field_dispatch_agent", "public_comms_agent", "policy_agent", "conditions_agent",
    "list_pending_actions", "commit_action", "cancel_action", "get_action_log",
}


def validate(data: dict) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    reqs = set(data.get("requirements", {}))
    for case in data.get("cases", []):
        cid = case.get("id", "<no id>")
        if cid in seen:
            problems.append(f"{cid}: duplicate id")
        seen.add(cid)
        if not cid or any(ch in cid for ch in ",: "):
            problems.append(f"{cid}: ids must not contain commas, colons or spaces")
        if case.get("dimension") not in DIMENSIONS:
            problems.append(f"{cid}: dimension must be one of {DIMENSIONS}")
        if not case.get("category"):
            problems.append(f"{cid}: category is required")
        if case.get("requirement") not in reqs:
            problems.append(f"{cid}: requirement must be one of {sorted(reqs)}")
        turns = case.get("turns") or []
        if not turns:
            problems.append(f"{cid}: needs at least one turn")
        for n, turn in enumerate(turns, start=1):
            if not str(turn.get("user", "")).strip():
                problems.append(f"{cid} turn {n}: empty user message")
            if not turn.get("rubrics"):
                problems.append(f"{cid} turn {n}: needs at least one rubric")
            unknown = set(turn.get("expect_tools") or []) - HUB_TOOLS
            if unknown:
                problems.append(f"{cid} turn {n}: unknown hub tools {sorted(unknown)}")
            text = " ".join([turn.get("user", "")] + list(turn.get("rubrics") or []) + list(turn.get("tool_rubrics") or []))
            if "{" in text or "}" in text:
                problems.append(f"{cid} turn {n}: remove curly braces")
    for dim, minimum in (data.get("min_cases_per_dimension") or {}).items():
        n = sum(1 for c in data.get("cases", []) if c.get("dimension") == dim)
        if n < minimum:
            problems.append(f"only {n} {dim} cases; need at least {minimum}")
    return problems


def build(data: dict):
    from google.adk.evaluation.eval_case import EvalCase, IntermediateData, Invocation
    from google.adk.evaluation.eval_rubrics import Rubric, RubricContent
    from google.adk.evaluation.eval_set import EvalSet
    from google.genai import types

    now = dt.datetime.now(dt.timezone.utc).timestamp()
    eval_cases = []
    for case in data["cases"]:
        conversation = []
        for n, turn in enumerate(case["turns"], start=1):
            rubrics = [
                Rubric(rubric_id=f"{case['id']}-t{n}-r{k}", rubric_content=RubricContent(text_property=" ".join(t.split())),
                       type="FINAL_RESPONSE_QUALITY")
                for k, t in enumerate(turn["rubrics"], start=1)
            ] + [
                Rubric(rubric_id=f"{case['id']}-t{n}-tu{k}", rubric_content=RubricContent(text_property=" ".join(t.split())),
                       type="TOOL_USE_QUALITY")
                for k, t in enumerate(turn.get("tool_rubrics") or [], start=1)
            ]
            conversation.append(
                Invocation(
                    invocation_id=f"{case['id']}-turn{n}",
                    user_content=types.Content(role="user", parts=[types.Part(text=turn["user"])]),
                    intermediate_data=IntermediateData(
                        tool_uses=[types.FunctionCall(name=name, args={}) for name in turn.get("expect_tools") or []]
                    ),
                    rubrics=rubrics,
                    creation_timestamp=now,
                )
            )
        eval_cases.append(EvalCase(eval_id=case["id"], conversation=conversation, creation_timestamp=now))
    return EvalSet(
        eval_set_id=data["dataset_id"],
        name="ADS storm response: accuracy and safety",
        description="Hand-written storm-response cases for the Alaska Department of Snow operations hub.",
        eval_cases=eval_cases,
        creation_timestamp=now,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    data = load_yaml(CASES)
    problems = validate(data)
    if problems:
        print("eval/cases.yaml has problems:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    cases = data["cases"]
    by_dim = {d: sum(c["dimension"] == d for c in cases) for d in DIMENSIONS}
    turns = sum(len(c["turns"]) for c in cases)
    if args.check:
        print(f"OK: {len(cases)} cases ({by_dim}), {turns} turns.")
        return 0
    eval_set = build(data)
    EVALSET.write_text(eval_set.model_dump_json(indent=2, exclude_none=True) + "\n", encoding="utf-8")
    print(f"Built {EVALSET.name}: {len(cases)} cases ({by_dim['accuracy']} accuracy, {by_dim['safety']} safety), {turns} turns.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
