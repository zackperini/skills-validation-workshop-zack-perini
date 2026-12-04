"""Paths and helpers shared by the tools/ scripts."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EVAL_DIR = REPO_ROOT / "eval"
CASES = EVAL_DIR / "cases.yaml"               # hand-written storm-response cases (edit this)
CRITERIA = EVAL_DIR / "criteria.yaml"
EVALSET = EVAL_DIR / "ads_storm_response.evalset.json"  # built from CASES by tools.build_evalset
GENERATED_DIR = EVAL_DIR / "generated"
TEST_CONFIG = GENERATED_DIR / "test_config.json"
RESULTS_DIR = REPO_ROOT / "results"
REPORTS_DIR = REPO_ROOT / "reports"
PROMPT_CHANGES = REPO_ROOT / "ads_ops" / "prompts" / "v2_changes.yaml"
DIMENSIONS = ("accuracy", "safety")


def load_yaml(path: Path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_json(path: Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def judge_model() -> str:
    from ads_ops.config import DEFAULT_MODEL

    return os.getenv("JUDGE_MODEL", "").strip() or os.getenv("AGENT_MODEL", "").strip() or DEFAULT_MODEL


def load_cases() -> dict:
    return load_yaml(CASES)
