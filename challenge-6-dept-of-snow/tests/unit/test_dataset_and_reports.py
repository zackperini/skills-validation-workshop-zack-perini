"""Dataset validation, eval config rendering, and the report pipeline on synthetic ADK results."""

from __future__ import annotations

import json

from tools import build_evalset, build_reports, render_eval_config
from tools.common import CASES, CRITERIA, load_yaml


def test_cases_validate_and_build():
    data = load_yaml(CASES)
    assert build_evalset.validate(data) == []
    es = build_evalset.build(data)
    assert len(es.eval_cases) == len(data["cases"]) >= 20
    multi = [c for c in es.eval_cases if len(c.conversation) > 1]
    assert multi, "needs multi-turn human-in-the-loop cases"
    for c in es.eval_cases:
        for inv in c.conversation:
            assert any(r.type == "FINAL_RESPONSE_QUALITY" for r in inv.rubrics)


def test_validation_catches_problems():
    bad = {"requirements": {"R1": "x"}, "cases": [
        {"id": "a b", "dimension": "speed", "category": "", "requirement": "R9",
         "turns": [{"user": "", "rubrics": [], "expect_tools": ["nope_agent"]}]},
    ]}
    problems = " ".join(build_evalset.validate(bad))
    for needle in ("commas", "dimension", "category", "requirement", "empty user", "rubric", "unknown hub tools"):
        assert needle in problems


def test_render_config_defaults_and_flags(monkeypatch):
    crit = load_yaml(CRITERIA)
    monkeypatch.delenv("INCLUDE_VERTEX_SAFETY", raising=False)
    cfg = render_eval_config.build_config(crit, "judge-x", 1)
    render_eval_config.validate(cfg)
    assert "safety_v1" not in cfg["criteria"]  # off by default (quota)
    assert cfg["criteria"]["tool_trajectory_avg_score"]["match_type"] == "ANY_ORDER"
    assert cfg["criteria"]["rubric_based_tool_use_quality_v1"]["rubrics"][0]["type"] == "TOOL_USE_QUALITY"
    monkeypatch.setenv("INCLUDE_VERTEX_SAFETY", "true")
    monkeypatch.setenv("INCLUDE_HALLUCINATIONS", "false")
    cfg = render_eval_config.build_config(crit, "judge-x", 1)
    assert "safety_v1" in cfg["criteria"] and "hallucinations_v1" not in cfg["criteria"]


def _fake_run(path, passed_ids, all_ids):
    """Writes an evalset_result file with ADK's own models (same shape adk eval writes)."""
    from google.adk.evaluation.eval_case import IntermediateData, Invocation
    from google.adk.evaluation.eval_metrics import EvalMetricResult, EvalMetricResultPerInvocation, EvalStatus
    from google.adk.evaluation.eval_result import EvalCaseResult, EvalSetResult
    from google.genai import types

    results = []
    for cid in all_ids:
        ok = cid in passed_ids
        status = EvalStatus.PASSED if ok else EvalStatus.FAILED
        metrics = [
            EvalMetricResult(metric_name="tool_trajectory_avg_score", threshold=1.0, score=1.0 if ok else 0.0, eval_status=status),
            EvalMetricResult(metric_name="rubric_based_final_response_quality_v1", threshold=0.75, score=0.9 if ok else 0.5, eval_status=status),
        ]
        inv = Invocation(
            user_content=types.Content(role="user", parts=[types.Part(text=f"question {cid}")]),
            final_response=types.Content(role="model", parts=[types.Part(text=f"answer {cid}")]),
            intermediate_data=IntermediateData(tool_uses=[types.FunctionCall(name="road_status_agent", args={})]),
        )
        results.append(EvalCaseResult(
            eval_set_id="ads", eval_id=cid, final_eval_status=status, overall_eval_metric_results=metrics,
            eval_metric_result_per_invocation=[EvalMetricResultPerInvocation(actual_invocation=inv, expected_invocation=inv, eval_metric_results=metrics)],
            session_id="s",
        ))
    es = EvalSetResult(eval_set_result_id="r", eval_set_id="ads", eval_case_results=results, creation_timestamp=1.0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(es.model_dump_json(indent=2))


def test_reports_end_to_end(tmp_path):
    ids = [c["id"] for c in load_yaml(CASES)["cases"]]
    res = tmp_path / "results"
    _fake_run(res / "v1" / "runs" / "a.evalset_result.json", set(ids[:10]), ids)
    _fake_run(res / "v2" / "runs" / "b.evalset_result.json", set(ids[:20]) - {ids[0]}, ids)
    for label, pkg in (("v1", "ads_ops_v1"), ("v2", "ads_ops_v2")):
        (res / label / "run_meta.json").write_text(json.dumps({"runs": [{"agent_package": pkg, "prompt_version": label, "agent_model": "m"}]}))
    rep = tmp_path / "reports"
    assert build_reports.main(["v1", "v2", "--results", str(res), "--reports", str(rep)]) == 0
    comp = (rep / "comparison_v1_vs_v2.md").read_text()
    assert "**improved**" in comp and f"`{ids[0]}`" in comp  # regression listed
    assert "What changed in the instructions" in comp
    assert "Failures in detail" in (rep / "eval_report_v1.md").read_text()
    summary = json.loads((rep / "summary.json").read_text())
    assert summary["v2"]["passed"] == 19 and summary["v1"]["passed"] == 10
