"""Lists the Gemini text models your project can see, and optionally tests each one.

  python -m tools.list_models           list base Gemini models from Vertex AI
  python -m tools.list_models --ping    also send each one a tiny request (no retries)

The list shows what is published, not what has quota left; --ping shows that.
"""

from __future__ import annotations

import argparse
import sys

SKIP = ("image", "tts", "live", "audio", "embedding", "imagen", "veo", "lyria", "robotics", "transcri", "translat")


def list_gemini_models(client) -> list[str]:
    names = set()
    for model in client.models.list(config={"query_base": True, "page_size": 100}):
        name = (model.name or "").split("/")[-1]
        if name.startswith("gemini") and not any(s in name for s in SKIP):
            names.add(name)
    return sorted(names)


def ping(client, model: str) -> str:
    from google.genai import types

    try:
        r = client.models.generate_content(
            model=model,
            contents="Reply with the single word OK.",
            # No output cap: Flash and Pro models think first, and thinking counts toward
            # max_output_tokens, so a tiny cap made working models look broken.
            config=types.GenerateContentConfig(temperature=0),
        )
        return f"OK      replied {(r.text or '').strip()[:12]!r}"
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "code", None) or getattr(exc, "status_code", "")
        return f"FAIL    {code} {str(exc).splitlines()[0][:90]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ping", action="store_true")
    parser.add_argument("models", nargs="*", help="Ping only these model IDs instead of listing.")
    args = parser.parse_args(argv)

    import harvest_core.config  # noqa: F401  (loads .env and the Vertex AI defaults)
    from google import genai
    from google.genai import types

    # No retries here: we want a quick yes/no per model.
    client = genai.Client(vertexai=True, http_options=types.HttpOptions(timeout=60_000))
    models = args.models or list_gemini_models(client)
    if not models:
        print("No Gemini models listed. Try naming them: python -m tools.list_models --ping MODEL_ID ...")
        return 1
    for m in models:
        print(f"{m:40} {ping(client, m) if (args.ping or args.models) else ''}".rstrip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
