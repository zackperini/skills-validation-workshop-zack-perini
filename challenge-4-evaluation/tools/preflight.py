"""Checks that this terminal can reach Gemini on Vertex AI before a long run.

  python -m tools.preflight          credentials, project and packages
  python -m tools.preflight --ping   also sends a tiny request to each model

--ping is the quickest way to find out whether a model is out of quota (or not
available in your project) before you switch AGENT_MODEL / JUDGE_MODEL in .env.
"""

from __future__ import annotations

import argparse
import os
import sys

from tools.common import retry_call


def check_environment() -> list[str]:
    problems = []
    if sys.version_info < (3, 11):
        problems.append(f"Python 3.11+ is required, this is {sys.version.split()[0]}")
    try:
        import google.adk  # noqa: F401
        from google.adk.evaluation import local_eval_service  # noqa: F401  (eval extras installed?)
    except ImportError as exc:
        problems.append(f"ADK with eval extras is not installed ({exc}); run: pip install -r requirements.txt")
    try:
        import google.auth

        _, adc_project = google.auth.default()
    except Exception as exc:  # noqa: BLE001
        problems.append(
            "No Application Default Credentials found "
            f"({type(exc).__name__}). Run: gcloud auth application-default login"
        )
        adc_project = None
    project = os.getenv("GOOGLE_CLOUD_PROJECT") or adc_project
    if project and project.startswith("your-"):
        problems.append("GOOGLE_CLOUD_PROJECT in .env is still the placeholder; set your lab project id")
    elif not project:
        problems.append("No project: set GOOGLE_CLOUD_PROJECT in .env (or gcloud config set project ...)")
    else:
        os.environ.setdefault("GOOGLE_CLOUD_PROJECT", project)
    return problems


def ping(model: str, settings) -> str:
    from google import genai
    from google.genai import types

    from harvest_core.config import http_retry_options

    client = genai.Client(vertexai=True, http_options=types.HttpOptions(retry_options=http_retry_options(settings)))

    def call():
        r = client.models.generate_content(
            model=model,
            contents="Reply with the single word OK.",
            # No output cap: Flash and Pro models think first, and thinking counts toward
            # max_output_tokens, so a tiny cap made working models look broken.
            config=types.GenerateContentConfig(temperature=0),
        )
        return (r.text or "").strip()

    return retry_call(call, attempts=3, initial_delay=5, max_delay=30, label=f"ping {model}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ping", action="store_true")
    args = parser.parse_args(argv)

    from harvest_core.config import Settings

    problems = check_environment()
    settings = Settings.from_env()
    print(f"Project:  {os.getenv('GOOGLE_CLOUD_PROJECT', '?')}  Location: {os.getenv('GOOGLE_CLOUD_LOCATION')}")
    print(f"Models:   agent={settings.agent_model}  judge={settings.judge_model}  dataset={settings.dataset_model}")
    if problems:
        for p in problems:
            print(f"FAIL  {p}", file=sys.stderr)
        return 1
    print("OK    credentials, project and packages")

    if args.ping:
        failed = False
        for model in dict.fromkeys([settings.agent_model, settings.judge_model, settings.dataset_model]):
            try:
                reply = ping(model, settings)
                print(f"OK    {model} replied: {reply[:20]!r}")
            except Exception as exc:  # noqa: BLE001
                failed = True
                print(f"FAIL  {model}: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        if failed:
            print("Hint: set AGENT_MODEL / JUDGE_MODEL in .env to a model with quota, then rerun.", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
