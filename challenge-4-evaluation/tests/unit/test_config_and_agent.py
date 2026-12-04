"""Settings from the environment and the agent factory."""

import pytest

from harvest_core.config import RETRY_STATUS_CODES, Settings, http_retry_options


@pytest.fixture
def clean_env(monkeypatch):
    for name in (
        "AGENT_MODEL", "JUDGE_MODEL", "DATASET_MODEL", "MODEL_RETRY_ATTEMPTS", "MODEL_RETRY_INITIAL_DELAY",
        "MODEL_RETRY_MAX_DELAY", "JUDGE_NUM_SAMPLES", "INCLUDE_VERTEX_SAFETY",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_defaults(clean_env):
    s = Settings.from_env()
    assert s.agent_model == "gemini-4-hydrogen"
    assert s.judge_model == s.agent_model
    assert s.dataset_model == s.judge_model
    assert s.retry_attempts >= 3
    assert s.include_vertex_safety is True


def test_models_are_configurable(clean_env):
    clean_env.setenv("AGENT_MODEL", "gemini-3.6-flash")
    clean_env.setenv("JUDGE_MODEL", "gemini-3.6-pro")
    s = Settings.from_env()
    assert (s.agent_model, s.judge_model, s.dataset_model) == ("gemini-3.6-flash", "gemini-3.6-pro", "gemini-3.6-pro")


@pytest.mark.parametrize("name,value", [("MODEL_RETRY_ATTEMPTS", "lots"), ("MODEL_RETRY_ATTEMPTS", "0"), ("INCLUDE_VERTEX_SAFETY", "maybe")])
def test_bad_values_fail_loudly(clean_env, name, value):
    clean_env.setenv(name, value)
    with pytest.raises(ValueError):
        Settings.from_env()


def test_retry_options_cover_quota_errors(clean_env):
    clean_env.setenv("MODEL_RETRY_ATTEMPTS", "8")
    opts = http_retry_options()
    assert opts.attempts == 8
    assert 429 in opts.http_status_codes and 503 in opts.http_status_codes
    assert set(opts.http_status_codes) == set(RETRY_STATUS_CODES)
    assert opts.exp_base == 2.0 and opts.jitter


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_factory_builds_agent(clean_env, version):
    from harvest_core.agent_factory import build_agent, build_instruction

    clean_env.setenv("AGENT_MODEL", "gemini-3.6-flash")
    agent = build_agent(version)
    assert agent.name == f"harvest_agent_{version}"
    assert agent.model.model == "gemini-3.6-flash"
    assert agent.model.retry_options.attempts >= 3
    assert agent.instruction == build_instruction(version)
    assert agent.tools == []


def test_agent_packages_differ_only_in_instructions():
    import harvest_agent_v1.agent as a1
    import harvest_agent_v2.agent as a2

    assert a1.root_agent.instruction != a2.root_agent.instruction
    assert a1.root_agent.model.model == a2.root_agent.model.model
    assert a1.root_agent.generate_content_config == a2.root_agent.generate_content_config
