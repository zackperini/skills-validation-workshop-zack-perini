#!/usr/bin/env bash
# Step 00: create .venv and install Python packages. Safe to re-run.
#   bash scripts/00_install.sh
set -euo pipefail
cd "$(dirname "$0")/.."
# ADK's MCP support does not import on Python 3.14; prefer 3.12, then 3.13.
if [[ -z "${PYTHON:-}" ]]; then
  for c in python3.12 python3.13 python3; do command -v "$c" >/dev/null 2>&1 && { PYTHON="$c"; break; }; done
fi
PY="${PYTHON}"
echo "Using $("$PY" --version) at $(command -v "$PY")"
case "$("$PY" -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")')" in
  3.10|3.11|3.12|3.13) ;;
  *) echo "ERROR: need Python 3.10-3.13 (3.12 recommended). Install one (brew install python@3.12, or uv python install 3.12) and re-run, e.g. PYTHON=python3.12 bash scripts/00_install.sh" >&2; exit 1 ;;
esac
if [[ ! -d .venv ]]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --upgrade pip >/dev/null
pip install -r requirements.txt
[[ -f .env ]] || { cp .env.example .env; echo "Created .env from .env.example; check GOOGLE_CLOUD_PROJECT."; }
echo "Done. Activate with: source .venv/bin/activate"
