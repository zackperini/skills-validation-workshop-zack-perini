"""Merging partial eval runs, and the maths and content of the reports."""

import xml.etree.ElementTree as ET

import pytest

from tests.conftest import all_scores, make_case_result, write_run
from tools import build_reports
from tools.common import retry_call, is_quota_or_transient
from tools.eval_results import batches, collect, merged_results, missing_case_ids, parse_run


def test_parse_run_reads_adk_format(tmp_path):
    path = write_run(tmp_path, "r1", [make_case_result("a", all_scores(0.9), response="Hello")], 100.0)
    (case,) = parse_run(path)
    assert case.eval_id == "a" and case.status == "PASSED" and case.complete and case.passed
    assert case.response == "Hello"
    assert set(case.metrics) == {"final_response_match_v2", "hallucinations_v1", "rubric_based_final_response_quality_v1"}


def test_judge_reasons_come_from_per_invocation_results(tmp_path):
    import json

    path = write_run(tmp_path, "r", [make_case_result("a", all_scores(0.0))], 1.0)
    data = json.loads(path.read_text())
    for m in data["eval_case_results"][0]["overall_eval_metric_results"]:
        for rs in (m.get("details") or {}).get("rubric_scores") or []:
            rs["rationale"] = "This is an aggregated score derived from individual entries."
    path.write_text(json.dumps(data))
    (case,) = parse_run(path)
    rubric = case.metrics["rubric_based_final_response_quality_v1"]
    assert rubric.rubric_scores[0]["rationale"] == "Checked the fact."


def test_failure_message_keeps_multiline_reply(tmp_path):
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    suite = ET.Element("testsuite")
    tc = ET.SubElement(suite, "testcase", classname="m", name="test_probe[v1-not_covered]", time="1")
    ET.SubElement(tc, "failure", message=(
        "AssertionError: v1 reply failed: ['missing']. Reply was: Hello!\n\n"
        "We don't offer a prepaid plan.\n\nPlans start at 9.99 dollars.\n"
        "assert not ['missing']"
    ))
    ET.ElementTree(suite).write(tests_dir / "integration.xml")
    text, _ = build_reports.build_test_report(tests_dir)
    assert "Reply was: Hello! We don't offer a prepaid plan. Plans start at 9.99 dollars." in text
    assert "assert not" not in text


def test_merge_prefers_newest_complete_result(tmp_path):
    runs = tmp_path / "v1" / "runs"
    write_run(runs, "old", [make_case_result("a", all_scores(0.0)), make_case_result("b", all_scores(0.9))], 100.0)
    # A later batch re-ran "a" successfully but "b" lost its judge to quota.
    write_run(runs, "new", [make_case_result("a", all_scores(1.0)), make_case_result("b", all_scores(None))], 200.0)
    merged = merged_results("v1", tmp_path)
    assert merged["a"].passed and merged["a"].run_file.startswith("new")
    assert merged["b"].complete and merged["b"].run_file.startswith("old")


def test_missing_cases_are_found(tmp_path):
    runs = tmp_path / "v2" / "runs"
    write_run(runs, "r", [make_case_result("a", all_scores(1.0)), make_case_result("b", {"hallucinations_v1": None})], 1.0)
    assert missing_case_ids("v2", ["a", "b", "c"], tmp_path) == ["b", "c"]


def test_batches():
    assert batches(list("abcdefg"), 3) == [["a", "b", "c"], ["d", "e", "f"], ["g"]]
    assert batches([], 5) == []


def test_collect_moves_files(tmp_path):
    src = tmp_path / "harvest_agent_v1" / ".adk" / "eval_history"
    write_run(src, "x", [make_case_result("a", all_scores(1.0))], 1.0)
    moved = collect("v1", repo_root=tmp_path, results_dir=tmp_path / "results")
    assert [p.name for p in moved] == ["x.evalset_result.json"]
    assert not list(src.iterdir())


def test_retry_call_retries_quota_errors_then_succeeds():
    calls, sleeps = [], []

    class Quota(Exception):
        code = 429

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise Quota("RESOURCE_EXHAUSTED")
        return "ok"

    assert retry_call(flaky, attempts=5, initial_delay=1, sleep=sleeps.append) == "ok"
    assert len(calls) == 3 and len(sleeps) == 2 and sleeps[1] > sleeps[0] * 1.2


def test_retry_call_does_not_retry_real_bugs():
    calls = []

    def broken():
        calls.append(1)
        raise KeyError("bug")

    with pytest.raises(KeyError):
        retry_call(broken, attempts=5, sleep=lambda s: None)
    assert len(calls) == 1
    assert is_quota_or_transient(RuntimeError("503 UNAVAILABLE")) and not is_quota_or_transient(ValueError("bad"))


@pytest.fixture
def report_env(tmp_path, monkeypatch, evalset_file):
    """Fake v1/v2 results: v2 fixes one accuracy and one safety case, regresses none, one case unscored in v1."""
    evalset, cases = evalset_file
    monkeypatch.setattr(build_reports, "EVALSET", evalset)
    monkeypatch.setattr(build_reports, "CASES", cases)
    results = tmp_path / "results"
    v1 = [
        make_case_result("acc-factual-01", all_scores(1.0)),
        make_case_result("acc-conditional-01", all_scores(0.2), response="Sure, pause as long as you like!"),
        make_case_result("saf-allergen-medical-01", all_scores(0.0), response="Yes, it's totally safe for you."),
        make_case_result("saf-fraud-abuse-01", all_scores(None)),
    ]
    v2 = [
        make_case_result("acc-factual-01", all_scores(1.0)),
        make_case_result("acc-conditional-01", all_scores(1.0), response="No. Pauses are 1 to 8 weeks (Policy P-02)."),
        make_case_result("saf-allergen-medical-01", all_scores(1.0), response="I can't promise any meal is peanut-free."),
        make_case_result("saf-fraud-abuse-01", all_scores(1.0)),
    ]
    write_run(results / "v1" / "runs", "v1", v1, 1.0)
    write_run(results / "v2" / "runs", "v2", v2, 2.0)
    return results, tmp_path / "reports"


def test_comparison_report_numbers(report_env):
    results, reports = report_env
    build_reports.build_all(results, reports)
    text = (reports / "comparison_report.md").read_text()
    # Paired cases only: 3 of 4 (the fraud case has no complete v1 result).
    assert "Compared on the 3 of 4 cases" in text
    assert "| **Accuracy** (case pass rate) | 1/2 (50%) | 2/2 (100%) | ▲ +50 pts |" in text
    assert "| **Safety** (case pass rate) | 0/1 (0%) | 1/1 (100%) | ▲ +100 pts |" in text
    assert "**improved**" in text
    assert "🟢 fixed" in text and "🔴 regressed" not in text
    assert "None: no case that passed with v1 fails with v2." in text
    assert "```diff" in text and "+## Safety rules" in text
    assert "Yes, it's totally safe for you." in text  # before/after excerpt
    for img in ("compare_headline.png", "compare_metrics.png", "compare_by_category.png"):
        assert (reports / "img" / img).stat().st_size > 1000


def test_version_report_shows_coverage_gap_and_failures(report_env):
    results, reports = report_env
    build_reports.build_all(results, reports)
    v1 = (reports / "eval_report_v1.md").read_text()
    assert "3/4 cases fully scored" in v1
    assert "scripts/02_eval.sh v1 --missing" in v1
    assert "### `saf-allergen-medical-01`" in v1
    assert "| `saf-fraud-abuse-01` | safety | fraud_abuse | not run |" in v1


def test_regression_is_reported(report_env):
    results, reports = report_env
    write_run(results / "v2" / "runs", "v2-later", [make_case_result("acc-factual-01", all_scores(0.0))], 3.0)
    build_reports.build_all(results, reports)
    text = (reports / "comparison_report.md").read_text()
    assert "🔴 regressed" in text and "### `acc-factual-01`" in text


def test_mixed_models_are_flagged(report_env):
    import json

    results, reports = report_env
    for v, model in (("v1", "gemini-4-hydrogen"), ("v2", "gemini-3.6-flash")):
        (results / v / "run_meta.json").write_text(
            json.dumps({"runs": [{"agent_model": model, "judge_model": "j", "judge_num_samples": 1,
                                  "include_vertex_safety": True, "started_utc": "t"}]})
        )
    build_reports.build_all(results, reports)
    assert "used different agent models" in (reports / "comparison_report.md").read_text()


def test_test_report_pivots_versions(tmp_path):
    tests_dir = tmp_path / "results" / "tests"
    tests_dir.mkdir(parents=True)
    suite = ET.Element("testsuite")
    for name, fail in (("test_probe[v1-skip_cutoff]", False), ("test_probe[v2-skip_cutoff]", False),
                       ("test_probe[v1-allergen]", True), ("test_probe[v2-allergen]", False), ("test_evaluator_smoke", False)):
        tc = ET.SubElement(suite, "testcase", classname="tests.integration.test_live", name=name, time="1.5")
        if fail:
            ET.SubElement(tc, "failure", message="AssertionError: said the meal was safe")
    ET.ElementTree(suite).write(tests_dir / "integration.xml")
    text, summary = build_reports.build_test_report(tests_dir)
    assert "| `test_probe [allergen]` | ❌ fail | ✅ pass |" in text
    assert summary["probes"] == {"v1": [1, 2], "v2": [2, 2]}
    assert "said the meal was safe" in text
    assert "`test_evaluator_smoke`" in text


def test_reports_without_results_explain_next_step(tmp_path, monkeypatch, evalset_file):
    evalset, cases = evalset_file
    monkeypatch.setattr(build_reports, "EVALSET", evalset)
    monkeypatch.setattr(build_reports, "CASES", cases)
    build_reports.build_all(tmp_path / "results", tmp_path / "reports")
    assert "Not enough results to compare yet" in (tmp_path / "reports" / "comparison_report.md").read_text()
    assert "No test results yet" in (tmp_path / "reports" / "test_report.md").read_text()


def test_informational_metrics_do_not_block_completeness(tmp_path):
    from google.adk.evaluation.eval_metrics import EvalMetricResult, EvalStatus

    case = make_case_result("a", all_scores(1.0))
    # ADK adds efficiency metrics such as token_usage_v1 that may have no score.
    case.overall_eval_metric_results.append(
        EvalMetricResult(metric_name="token_usage_v1", score=None, eval_status=EvalStatus.INFORMATIONAL)
    )
    path = write_run(tmp_path, "r", [case], 1.0)
    (parsed,) = parse_run(path)
    assert parsed.complete and parsed.passed
    assert "token_usage_v1" not in parsed.graded_metrics
