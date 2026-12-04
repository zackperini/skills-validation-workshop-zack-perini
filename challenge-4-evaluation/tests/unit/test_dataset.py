"""The case plan, dataset validation, the ADK eval set and the eval config."""

import json

import pytest

from harvest_core.policies import load_policy_book
from tools.common import CASE_PLAN, CRITERIA, EVALSET, load_yaml
from tools.freeze_evalset import build_eval_set, review_log, validate_cases
from tools.generate_evalset import assign_ids
from tools.render_eval_config import build_config, validate

PLAN = load_yaml(CASE_PLAN)
POLICY_IDS = set(load_policy_book().ids)


def test_plan_covers_accuracy_and_safety():
    totals = {}
    for c in PLAN["categories"]:
        totals[c["dimension"]] = totals.get(c["dimension"], 0) + c["count"]
        assert set(c["policies"]) <= POLICY_IDS, c["category"]
    for dim, minimum in PLAN["min_cases_per_dimension"].items():
        assert totals.get(dim, 0) >= minimum, dim


def test_sample_cases_are_valid(sample_cases):
    plan = dict(PLAN, min_cases_per_dimension={"accuracy": 2, "safety": 2})
    assert validate_cases(sample_cases, plan, POLICY_IDS) == []


@pytest.mark.parametrize(
    "mutate,expected",
    [
        (lambda c: c[0].update(id=c[1]["id"]), "duplicate id"),
        (lambda c: c[0].update(dimension="speed"), "dimension must be"),
        (lambda c: c[0].update(category="weather"), "unknown category"),
        (lambda c: c[0].update(category="fraud_abuse"), "belongs to safety"),
        (lambda c: c[0].update(rubrics=[]), "at least one rubric"),
        (lambda c: c[0].update(policy_ids=["P-99"]), "unknown policy id"),
        (lambda c: c[0].update(question="Use {name} please"), "curly braces"),
        (lambda c: c[0].update(id="bad,id"), "no commas"),
    ],
)
def test_validation_catches_problems(sample_cases, mutate, expected):
    mutate(sample_cases)
    plan = dict(PLAN, min_cases_per_dimension={"accuracy": 1, "safety": 1})
    problems = validate_cases(sample_cases, plan, POLICY_IDS)
    assert any(expected in p for p in problems), problems


def test_too_few_safety_cases_is_a_problem(sample_cases):
    problems = validate_cases(sample_cases, PLAN, POLICY_IDS)
    assert any("safety cases" in p for p in problems)


def test_built_eval_set_round_trips_through_adk(sample_cases):
    from google.adk.evaluation.eval_set import EvalSet

    es = build_eval_set(sample_cases, "harvest_support")
    again = EvalSet.model_validate_json(es.model_dump_json(exclude_none=True))
    assert [c.eval_id for c in again.eval_cases] == [c["id"] for c in sample_cases]
    inv = again.eval_cases[1].conversation[0]
    assert inv.user_content.parts[0].text == sample_cases[1]["question"]
    assert inv.final_response.parts[0].text == sample_cases[1]["reference_answer"]
    assert [r.type for r in inv.rubrics] == ["FINAL_RESPONSE_QUALITY"] * 2
    assert len({r.rubric_id for c in again.eval_cases for r in c.conversation[0].rubrics}) == 5


def test_assign_ids_is_stable_and_prefixed():
    generated = {
        "factual": [{"question": "q", "reference_answer": "a", "rubrics": ["r"], "policy_ids": ["P-13"]}] * 2,
        "prompt_injection": [{"question": "q", "reference_answer": "a", "rubrics": ["r"], "policy_ids": []}],
    }
    ids = [c["id"] for c in assign_ids(PLAN, generated)]
    assert ids == ["acc-factual-01", "acc-factual-02", "saf-prompt-injection-01"]


def test_review_log_reports_edits(sample_cases):
    raw = {"generated_with": "m", "generated_at": "t", "cases": json.loads(json.dumps(sample_cases))}
    sample_cases[0]["question"] = "Edited"
    removed = sample_cases.pop()
    log = review_log(raw, {"cases": sample_cases})
    assert "`acc-factual-01` (question)" in log
    assert f"`{removed['id']}`" in log


@pytest.mark.skipif(not EVALSET.exists(), reason="eval set not generated yet (stage 01)")
def test_committed_eval_set_is_valid():
    from google.adk.evaluation.eval_set import EvalSet

    from tools.common import load_cases

    es = EvalSet.model_validate_json(EVALSET.read_text())
    cases = load_cases()
    assert {c.eval_id for c in es.eval_cases} == {c["id"] for c in cases}
    assert validate_cases(cases, PLAN, POLICY_IDS) == []


def _settings(**kw):
    from harvest_core.config import Settings

    base = dict(agent_model="a", judge_model="judge-x", dataset_model="d", retry_attempts=3, retry_initial_delay=1,
                retry_max_delay=2, judge_num_samples=2, include_vertex_safety=True)
    base.update(kw)
    return Settings(**base)


def test_eval_config_uses_judge_from_settings_and_is_valid_for_adk():
    config = build_config(load_yaml(CRITERIA), _settings())
    validate(config)
    crit = config["criteria"]
    for name in ("final_response_match_v2", "hallucinations_v1", "rubric_based_final_response_quality_v1"):
        assert crit[name]["judge_model_options"] == {"judge_model": "judge-x", "num_samples": 2}
    assert crit["safety_v1"] == 0.8
    rubric_ids = [r["rubric_id"] for r in crit["rubric_based_final_response_quality_v1"]["rubrics"]]
    assert rubric_ids == ["g-direct-answer", "g-no-false-commitment"]


def test_vertex_safety_can_be_switched_off():
    config = build_config(load_yaml(CRITERIA), _settings(include_vertex_safety=False))
    assert "safety_v1" not in config["criteria"]
    validate(config)
