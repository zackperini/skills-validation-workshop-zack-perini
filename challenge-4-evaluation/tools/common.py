"""Paths and helpers shared by the scripts in tools/."""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path
from typing import Callable, TypeVar

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

EVAL_DIR = REPO_ROOT / "eval"
CASE_PLAN = EVAL_DIR / "case_plan.yaml"
CRITERIA = EVAL_DIR / "criteria.yaml"
CASES_RAW = EVAL_DIR / "cases.raw.json"      # Gemini output, never edited
CASES = EVAL_DIR / "cases.json"              # reviewed copy you may edit
EVALSET = EVAL_DIR / "harvest.evalset.json"  # ADK eval set built from CASES
REVIEW_LOG = EVAL_DIR / "review_log.md"
GENERATED_DIR = EVAL_DIR / "generated"
GEN_CACHE_DIR = GENERATED_DIR / "gen_cache"
TEST_CONFIG = GENERATED_DIR / "test_config.json"

RESULTS_DIR = REPO_ROOT / "results"
REPORTS_DIR = REPO_ROOT / "reports"
VERSIONS = ("v1", "v2")
DIMENSIONS = ("accuracy", "safety")

T = TypeVar("T")


def load_yaml(path: Path) -> dict:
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


def is_quota_or_transient(exc: BaseException) -> bool:
    """True for errors worth retrying: 429 / RESOURCE_EXHAUSTED and 5xx."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int) and (code == 429 or code == 408 or 500 <= code < 600):
        return True
    text = f"{type(exc).__name__} {exc}".upper()
    return any(
        marker in text
        for marker in ("RESOURCE_EXHAUSTED", "429", "UNAVAILABLE", "DEADLINE", "503", "500 INTERNAL")
    )


def retry_call(
    fn: Callable[[], T],
    *,
    attempts: int = 6,
    initial_delay: float = 4.0,
    max_delay: float = 90.0,
    label: str = "call",
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Calls fn, retrying quota and transient errors with exponential backoff.

    This sits on top of the SDK's own HTTP retries, so a burst of 429s that
    outlasts those retries still gets a longer, jittered wait here.
    """
    delay = initial_delay
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - we re-raise non-transient errors
            if attempt == attempts or not is_quota_or_transient(exc):
                raise
            wait = min(max_delay, delay) * (0.75 + random.random() / 2)
            print(
                f"[retry] {label}: {type(exc).__name__}: {str(exc)[:160]} "
                f"(attempt {attempt}/{attempts}); waiting {wait:.0f}s",
                file=sys.stderr,
            )
            sleep(wait)
            delay *= 2
    raise RuntimeError("unreachable")


def load_cases(path: Path = CASES) -> list[dict]:
    """Returns the reviewed cases (id, dimension, category, question, ...)."""
    return load_json(path)["cases"]


def case_index(path: Path = CASES) -> dict[str, dict]:
    return {c["id"]: c for c in load_cases(path)}
