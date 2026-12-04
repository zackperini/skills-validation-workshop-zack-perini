"""Builds eval/generated/test_config.json for `adk eval` from eval/criteria.yaml.

Judge model, judge samples and optional metrics come from .env:
  JUDGE_MODEL (default AGENT_MODEL), JUDGE_NUM_SAMPLES (default 1),
  INCLUDE_HALLUCINATIONS (default true), INCLUDE_VERTEX_SAFETY (default false).
"""

from __future__ import annotations

import argparse
import os
import sys

from tools.common import CRITERIA, TEST_CONFIG, env_bool, judge_model, load_yaml, write_json

OPTIONAL_DEFAULTS = {"INCLUDE_HALLUCINATIONS": True, "INCLUDE_VERTEX_SAFETY": False}


def enabled(spec: dict) -> bool:
    flag = spec.get("enabled_env")
    return True if not flag else env_bool(flag, OPTIONAL_DEFAULTS.get(flag, True))


def build_config(criteria: dict, judge: str, samples: int) -> dict:
    out: dict = {}
    for name, spec in criteria["metrics"].items():
        if not enabled(spec):
            continue
        entry: dict = {"threshold": float(spec["threshold"])}
        if name == "tool_trajectory_avg_score":
            entry["match_type"] = spec.get("match_type", "EXACT")
            entry["ignore_args"] = bool(spec.get("ignore_args", False))
        elif not spec.get("judged"):
            out[name] = float(spec["threshold"])
            continue
        if spec.get("judged"):
            entry["judge_model_options"] = {"judge_model": judge, "num_samples": samples}
        if spec.get("global_rubrics"):
            rtype = "TOOL_USE_QUALITY" if "tool_use" in name else "FINAL_RESPONSE_QUALITY"
            entry["rubrics"] = [
                {"rubric_id": r["id"], "rubric_content": {"text_property": " ".join(r["text"].split())}, "type": rtype}
                for r in spec["global_rubrics"]
            ]
        out[name] = entry
    return {"criteria": out}


def validate(config: dict) -> None:
    """Parses the config with ADK's own model so mistakes show up before a run."""
    from google.adk.evaluation.eval_config import EvalConfig, get_eval_metrics_from_config

    get_eval_metrics_from_config(EvalConfig.model_validate(config))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(TEST_CONFIG))
    args = parser.parse_args(argv)
    judge = judge_model()
    samples = int(os.getenv("JUDGE_NUM_SAMPLES", "1") or 1)
    config = build_config(load_yaml(CRITERIA), judge, samples)
    validate(config)
    from pathlib import Path

    write_json(Path(args.out), config)
    print(f"Eval config: judge={judge} samples={samples} metrics=[{', '.join(config['criteria'])}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
