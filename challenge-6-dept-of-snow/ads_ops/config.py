"""Settings for the ADS operations agent, read from the environment.

Local runs read the challenge folder's `.env` (one level above this package).
In Agent Runtime the same variables arrive through the deploy's env file, so
nothing here needs editing between local, eval and deployed runs.

Everything you might change mid-lab (a model out of quota, a different data
store, the prompt version) is an environment variable, never a code edit.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
CHALLENGE_DIR = PACKAGE_DIR.parent

try:  # python-dotenv ships with google-adk; guard anyway for the MCP subprocesses
    from dotenv import load_dotenv

    load_dotenv(CHALLENGE_DIR / ".env", override=False)
except ImportError:  # pragma: no cover
    pass

DEFAULT_MODEL = "gemini-3.7-flash"
PROMPT_VERSIONS = ("v1", "v2")
RETRY_STATUS_CODES = (408, 429, 500, 502, 503, 504)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, "").strip() or default


def _adc_project() -> str:
    try:
        import google.auth

        return google.auth.default()[1] or ""
    except Exception:  # noqa: BLE001 - no credentials yet (tests, first setup)
        return ""


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = _env(name)
    if not raw:
        return default
    value = int(raw)
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = _env(name)
    if not raw:
        return default
    value = float(raw)
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false, got {raw!r}")


@dataclass(frozen=True)
class Settings:
    project_id: str
    agent_model: str
    model_location: str
    prompt_version: str
    retry_attempts: int
    retry_initial_delay: float
    retry_max_delay: float
    datastore_id: str
    datastore_location: str
    state_db: str
    osrm_base_url: str
    osrm_min_interval_s: float
    http_user_agent: str

    @property
    def datastore_name(self) -> str:
        return (
            f"projects/{self.project_id}/locations/{self.datastore_location}"
            f"/collections/default_collection/dataStores/{self.datastore_id}"
        )

    @classmethod
    def from_env(cls) -> "Settings":
        # Gemini Enterprise / Vertex AI backend. ENTERPRISE takes priority over
        # the older VERTEXAI flag (Challenge 5 notes); set both for older SDKs.
        os.environ.setdefault("GOOGLE_GENAI_USE_ENTERPRISE", "1")
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
        version = _env("ADS_PROMPT_VERSION", "v2")
        if version not in PROMPT_VERSIONS:
            raise ValueError(f"ADS_PROMPT_VERSION must be one of {PROMPT_VERSIONS}, got {version!r}")
        return cls(
            # ADS_DATASTORE_PROJECT is written into the deployed agent's env so the RAG
            # tool never depends on the runtime setting GOOGLE_CLOUD_PROJECT.
            project_id=_env("ADS_DATASTORE_PROJECT") or _env("GOOGLE_CLOUD_PROJECT") or _adc_project(),
            agent_model=_env("AGENT_MODEL", DEFAULT_MODEL),
            model_location=_env("MODEL_LOCATION", "global"),
            prompt_version=version,
            retry_attempts=_env_int("MODEL_RETRY_ATTEMPTS", 6, minimum=1),
            retry_initial_delay=_env_float("MODEL_RETRY_INITIAL_DELAY", 4.0),
            retry_max_delay=_env_float("MODEL_RETRY_MAX_DELAY", 60.0),
            datastore_id=_env("ADS_DATASTORE_ID", "ads-policy-docs"),
            datastore_location=_env("ADS_DATASTORE_LOCATION", "global"),
            state_db=_env("ADS_STATE_DB", str(Path(tempfile.gettempdir()) / "ads_ops_state.db")),
            osrm_base_url=_env("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/"),
            osrm_min_interval_s=_env_float("OSRM_MIN_INTERVAL_S", 1.1),
            http_user_agent=_env(
                "ADS_HTTP_USER_AGENT",
                "ads-field-ops-prototype/1.0 (Google skills validation workshop; training lab)",
            ),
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
