"""Settings read from the environment (and the repo's .env file).

Everything that you might need to change during a lab, such as the model names
when one runs out of quota, lives here so that no code change is needed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent

# Load the repo-level .env once. Values already set in the shell win.
load_dotenv(REPO_ROOT / ".env", override=False)

DEFAULT_MODEL = "gemini-4-hydrogen"
RETRY_STATUS_CODES = (408, 429, 500, 502, 503, 504)


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false, got {raw!r}")


@dataclass(frozen=True)
class Settings:
    agent_model: str
    judge_model: str
    dataset_model: str
    retry_attempts: int
    retry_initial_delay: float
    retry_max_delay: float
    judge_num_samples: int
    include_vertex_safety: bool

    @classmethod
    def from_env(cls) -> "Settings":
        # Vertex AI is the backend in the lab project.
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

        agent_model = os.getenv("AGENT_MODEL", "").strip() or DEFAULT_MODEL
        judge_model = os.getenv("JUDGE_MODEL", "").strip() or agent_model
        dataset_model = os.getenv("DATASET_MODEL", "").strip() or judge_model
        return cls(
            agent_model=agent_model,
            judge_model=judge_model,
            dataset_model=dataset_model,
            retry_attempts=_env_int("MODEL_RETRY_ATTEMPTS", 6, minimum=1),
            retry_initial_delay=_env_float("MODEL_RETRY_INITIAL_DELAY", 4.0),
            retry_max_delay=_env_float("MODEL_RETRY_MAX_DELAY", 90.0),
            judge_num_samples=_env_int("JUDGE_NUM_SAMPLES", 1, minimum=1),
            include_vertex_safety=_env_bool("INCLUDE_VERTEX_SAFETY", True),
        )


def http_retry_options(settings: Settings | None = None):
    """Exponential backoff with jitter for 429 / RESOURCE_EXHAUSTED and 5xx."""
    from google.genai import types

    s = settings or Settings.from_env()
    return types.HttpRetryOptions(
        attempts=s.retry_attempts,
        initial_delay=s.retry_initial_delay,
        max_delay=s.retry_max_delay,
        exp_base=2.0,
        jitter=1.0,
        http_status_codes=list(RETRY_STATUS_CODES),
    )
