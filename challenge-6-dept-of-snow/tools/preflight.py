"""Checks this terminal before a long run (Challenge 4 pattern).

  python -m tools.preflight          credentials, project, packages, data store name
  python -m tools.preflight --ping   also sends a tiny request to AGENT_MODEL and JUDGE_MODEL

--ping is the quickest way to find out that a model is out of quota or not
available in the project before you change AGENT_MODEL / JUDGE_MODEL in .env.
"""

from __future__ import annotations

import argparse
import os
import sys

import tools.common  # noqa: F401  (puts the repo on sys.path)


def check_environment() -> list[str]:
    problems = []
    if not (3, 10) <= sys.version_info[:2] <= (3, 13):
        problems.append(
            f"Python {sys.version.split()[0]} in {sys.executable}: use 3.12 or 3.13 "
            "(3.14 breaks ADK's MCP imports). Recreate the venv: "
            "rm -rf .venv && PYTHON=python3.12 bash scripts/00_install.sh"
        )
    try:
        import google.adk  # noqa: F401
        from google.adk.evaluation import local_eval_service  # noqa: F401
    except ImportError as exc:
        problems.append(f"ADK (with eval extras) is not installed ({exc}); run: bash scripts/00_install.sh")
    try:
        # Import the module directly: google.adk.tools.mcp_tool hides the real error.
        from google.adk.tools.mcp_tool.mcp_toolset import McpToolset  # noqa: F401
        import mcp  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        problems.append(f"ADK's MCP support does not import: {type(exc).__name__}: {exc}")
    try:
        import google.auth

        _, adc_project = google.auth.default()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"No Application Default Credentials ({type(exc).__name__}). Run: gcloud auth application-default login")
        adc_project = None
    project = os.getenv("GOOGLE_CLOUD_PROJECT") or adc_project
    if not project:
        problems.append("No project: set GOOGLE_CLOUD_PROJECT in .env")
    return problems


def ping(model: str) -> str:
    from google import genai
    from google.genai import types

    from ads_ops.config import Settings, http_retry_options

    s = Settings.from_env()
    client = genai.Client(
        vertexai=True, project=os.getenv("GOOGLE_CLOUD_PROJECT"), location=s.model_location,
        http_options=types.HttpOptions(retry_options=http_retry_options(s)),
    )
    r = client.models.generate_content(model=model, contents="Reply with the single word OK.",
                                       config=types.GenerateContentConfig(temperature=0))
    return (r.text or "").strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ping", action="store_true")
    args = ap.parse_args(argv)

    problems = check_environment()
    if problems:  # stop before importing ads_ops, which builds the agent (and needs MCP)
        print(f"Python:     {sys.version.split()[0]} ({sys.executable})")
        for p in problems:
            print(f"FAIL  {p}", file=sys.stderr)
        return 1

    from ads_ops.config import Settings
    from tools.common import judge_model

    s = Settings.from_env()
    print(f"Project:    {os.getenv('GOOGLE_CLOUD_PROJECT', '?')}")
    print(f"Models:     agent={s.agent_model} (endpoint {s.model_location})  judge={judge_model()}")
    print(f"Prompts:    ADS_PROMPT_VERSION={s.prompt_version}")
    print(f"Data store: {s.datastore_name}")
    print(f"State DB:   {s.state_db}")
    print(f"OSRM:       {s.osrm_base_url} (min interval {s.osrm_min_interval_s}s)")
    print(f"Python:     {sys.version.split()[0]}")
    print("OK    credentials, project and packages")
    if args.ping:
        failed = False
        for model in dict.fromkeys([s.agent_model, judge_model()]):
            try:
                print(f"OK    {model} replied {ping(model)[:20]!r}")
            except Exception as exc:  # noqa: BLE001
                failed = True
                print(f"FAIL  {model}: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        if failed:
            print("Hint: set AGENT_MODEL / JUDGE_MODEL in .env to a model with quota, then re-run.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
