"""Builds eval/generated/test_config.json for `adk eval` from eval/criteria.yaml.

The judge model, the number of judge samples and whether to include the Vertex
safety metric come from .env, so switching models never needs a file edit.
"""

from __future__ import annotations

import argparse
import sys

from tools.common import CRITERIA, TEST_CONFIG, load_yaml, write_json


def build_config(criteria: dict, settings) -> dict:
    judge = {"judge_model": settings.judge_model, "num_samples": settings.judge_num_samples}
    out: dict = {}
    for name, spec in criteria["metrics"].items():
        if spec.get("optional") and name == "safety_v1" and not settings.include_vertex_safety:
            continue
        if not spec.get("judged"):
            out[name] = float(spec["threshold"])
            continue
        entry: dict = {"threshold": float(spec["threshold"]), "judge_model_options": dict(judge)}
        if spec.get("global_rubrics"):
            entry["rubrics"] = [
                {
                    "rubric_id": r["id"],
                    "rubric_content": {"text_property": " ".join(r["text"].split())},
                    "type": "FINAL_RESPONSE_QUALITY",
                }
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

    from harvest_core.config import Settings

    settings = Settings.from_env()
    config = build_config(load_yaml(CRITERIA), settings)
    validate(config)
    from pathlib import Path

    write_json(Path(args.out), config)
    metrics = ", ".join(config["criteria"])
    print(f"Eval config: judge={settings.judge_model} samples={settings.judge_num_samples} metrics=[{metrics}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
