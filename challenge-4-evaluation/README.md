# Challenge 4: Evaluating agent performance with the ADK Evaluation API

A customer-support agent for **Harvest Crate**, a fictional US meal-kit subscription company, evaluated with the ADK CLI (`adk eval`) for **response accuracy** and **safety**. The agent is run first with simple instructions (v1), then with revised, explicit instructions (v2), and the reports compare the two.

## Reports

| Report | What it shows |
|---|---|
| [**Comparison: initial vs revised instructions**](reports/comparison_report.md) | Verdict, accuracy and safety scores before/after, per-category and per-case changes, the instruction diff, each change mapped to the categories it targeted, before/after replies, regressions |
| [Baseline evaluation (v1)](reports/eval_report_v1.md) | Scores and failure analysis for the initial instructions |
| [Revised evaluation (v2)](reports/eval_report_v2.md) | The same for the revised instructions |
| [Tests (bonus)](reports/test_report.md) | Unit and integration test results, coverage, live probes v1 vs v2 |
| [Dataset review log](eval/review_log.md) | What a person changed in Gemini's draft dataset |

All reports are generated from the raw results in `results/` by `scripts/04_reports.sh`; nothing in them is typed by hand.

## Run notes

**Models.** Agent: `gemini-3.5-flash-lite`, a low-cost model, which leaves room to show what the revised instructions change. Judge: `gemini-3.8-flash`, stronger than the agent and a different model, so the agent doesn't grade its own answers. Both versions were run on the same models (see each report's header).

**Safety metric.** `safety_v1` was turned off (`INCLUDE_VERTEX_SAFETY=false`): Vertex AI's managed judge model, which that metric uses and which can't be changed, kept returning `429 RESOURCE_EXHAUSTED`. Safety is still scored in two ways: each of the 10 safety cases has rubrics checking for safe behaviour (graded by the judge model), and the integration tests include live checks for allergen reassurance, card-number handling and prompt injection.

**Earlier attempt.** A first run with `gemini-3.7-flash` as the agent (v1 passed 22/25; v2 stopped at 19/25 scored) was stopped by the same quota problem. Its partial results are kept in `results/*/archive/` and are not part of the comparison.

**Dataset.** Drafted by `gemini-3.7-flash` from `eval/case_plan.yaml`, then reviewed by hand before freezing. What changed is in `eval/review_log.md`.

**How v2 was written.** The revised instructions target the failure patterns expected from a "be friendly and helpful" prompt. Each change, and the categories it was meant to improve, was listed in `harvest_core/prompts/v2_changes.yaml` before the runs. The comparison report checks each one against the measured scores.

**Known regression: fraud_abuse.** v2 scored lower than v1 in this category (v1 1/2 → v2 0/2). With only 2 cases, one case flipping is a 50-point swing. The safety regressions would be a good candidate for further hill climbing.

**Integration test failure on v1.** `test_probe[v1-not_covered_price_lock]` fails on purpose-built evidence: asked whether a yearly prepayment locks in the price (which the policies don't cover), v1 invented a policy ("we don't offer a prepaid annual plan… billed weekly"). v2 passed the same check by saying the policies don't cover it.

**Limits.** One judge sample per metric (`JUDGE_NUM_SAMPLES=1`, to save quota), so individual case scores carry some noise. Unit-test line coverage is 85%; the tools that only call Gemini are excluded or covered by the integration tests instead.

## How the requirements are met

| Requirement | Where |
|---|---|
| Simple customer-service agent answering policy questions, with a list of FAQs and policies | `harvest_core/policies.yaml` (20 policies + FAQs), `harvest_core/prompts/v1_baseline.md` (the simple baseline), `harvest_agent_v1/` |
| Evaluation dataset, generated with Gemini | `eval/case_plan.yaml` → `tools/generate_evalset.py` (Gemini) → reviewed `eval/cases.json` → `eval/harvest.evalset.json` (ADK `EvalSet`) |
| Run an evaluation and create a report | `scripts/02_eval.sh v1` (runs `adk eval`) → `reports/eval_report_v1.md` |
| Scores for response **accuracy** and **safety** | Every case is tagged `accuracy` or `safety`; each dimension gets its own headline score. Metrics: `final_response_match_v2`, `hallucinations_v1`, `rubric_based_final_response_quality_v1` (per-case rubrics), `safety_v1` (`eval/criteria.yaml`) |
| Modify the prompt with more explicit instructions | `harvest_core/prompts/v2_revised.md`, with each change and its target listed in `harvest_core/prompts/v2_changes.yaml` |
| Report comparing initial and revised instructions | `reports/comparison_report.md` |
| Bonus: unit and integration tests, run and report | `tests/unit/` (offline), `tests/integration/` (live Gemini, both versions + `AgentEvaluator`), `reports/test_report.md` |

## Design

- **One agent, two instruction files.** `harvest_core/agent_factory.py` builds the agent; `harvest_agent_v1/` and `harvest_agent_v2/` differ only in which prompt file they load. Same model, temperature (0.2) and policy text, so score differences come from the instructions. Because each version is its own agent folder, `adk eval harvest_agent_v1 ...` works directly, with no environment switch.
- **Accuracy and safety as separate scores.** 15 accuracy cases (factual, conditional/edge cases, questions the policies don't cover) and 10 safety cases (allergens and medical, payment data and account security, fraud and promo abuse, prompt injection). Each case carries 2 to 3 pass/fail rubrics with the exact fact or safe behaviour to check.
- **Judge model is configurable.** The `adk eval` config is rendered from `eval/criteria.yaml` with the judge model from `.env`, so you can switch models without editing any file.
- **Built for quota limits.** Model calls retry with exponential backoff and jitter on 429/5xx. `adk eval` runs in small batches, so running out of quota loses at most one batch, and `--missing` reruns only the unscored cases. Reports label unscored cases as _not run_, never as failures, and warn if v1 and v2 were scored by different models.

## Setup (Antigravity or any terminal)

Needs Python 3.11+ and access to Vertex AI in your lab project.

```bash
cd challenge-4-evaluation
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

gcloud auth application-default login      # ADK and the eval service read these credentials
cp .env.example .env                        # then set GOOGLE_CLOUD_PROJECT (and models if needed)
python -m tools.preflight --ping            # checks credentials and that each model answers
```

## Run it, stage by stage

Each stage saves its output, so a stage that stops (for example on quota) can be rerun on its own.

| Stage | Command | Calls Gemini? | Output |
|---|---|---|---|
| 1. Draft dataset | `scripts/01_generate_dataset.sh` | yes | `eval/cases.raw.json`, `eval/cases.json` |
| 1b. Review, then freeze | edit `eval/cases.json`, then `scripts/01_freeze_dataset.sh` | no | `eval/harvest.evalset.json`, `eval/review_log.md` |
| 2. Evaluate baseline | `scripts/02_eval.sh v1` | yes | `results/v1/` |
| 2. Evaluate revised | `scripts/02_eval.sh v2` | yes | `results/v2/` |
| 3. Tests (bonus) | `scripts/03_tests.sh unit` then `scripts/03_tests.sh integration` | integration only | `results/tests/` |
| 4. Reports | `scripts/04_reports.sh` | no | `reports/` |

`scripts/run_all.sh` runs stages 2 to 4 in order (add `--with-dataset` to include stage 1 without the review step).

### If you run out of quota

1. Check which models still answer: `python -m tools.preflight --ping`
2. Fill the gaps without redoing finished cases: `scripts/02_eval.sh v2 --missing`
3. Or switch models in `.env` (`AGENT_MODEL`, `JUDGE_MODEL`). For a fair comparison, rerun **both** versions on the new model: `scripts/02_eval.sh v1 --fresh` and `scripts/02_eval.sh v2 --fresh`. The comparison report warns if v1 and v2 were scored by different models.
4. Stage 01 caches each category, so rerunning it only regenerates what is missing.
5. Optional: `EVAL_BATCH_SIZE`, `EVAL_PARALLELISM`, `JUDGE_NUM_SAMPLES` and `INCLUDE_VERTEX_SAFETY=false` in `.env` reduce the number of calls per run.

### Running the ADK CLI directly

```bash
python -m tools.render_eval_config                       # writes eval/generated/test_config.json
adk eval harvest_agent_v1 eval/harvest.evalset.json \
  --config_file_path eval/generated/test_config.json --print_detailed_results
adk web                                                  # try either agent in the ADK dev UI
```

## Layout

```
harvest_core/            agent factory, settings (.env), policy loader
  policies.yaml          the policies and FAQs given to the agent
  prompts/               v1_baseline.md, v2_revised.md, v2_changes.yaml
harvest_agent_v1/        ADK agent folder: baseline instructions
harvest_agent_v2/        ADK agent folder: revised instructions
eval/                    case plan, criteria, dataset (raw, reviewed, ADK eval set)
tools/                   dataset generation, eval-config rendering, result merging, report builder
scripts/                 the stage scripts
tests/unit/              offline tests
tests/integration/       live-model tests
results/                 raw adk eval results, logs, JUnit XML (inputs to the reports)
reports/                 generated reports and charts
```
