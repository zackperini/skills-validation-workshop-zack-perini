#!/usr/bin/env bash
# Shared setup for the stage scripts. Sourced, not run.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# Use the repo's virtual environment if one exists and none is active.
if [[ -z "${VIRTUAL_ENV:-}" && -f .venv/bin/activate ]]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
PY="${PYTHON:-python}"

# Export everything in .env so adk, pytest and our tools all see the same values.
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

EVAL_BATCH_SIZE="${EVAL_BATCH_SIZE:-5}"
EVAL_PARALLELISM="${EVAL_PARALLELISM:-2}"
EVAL_MAX_PASSES="${EVAL_MAX_PASSES:-3}"
EVAL_COOLDOWN_SECONDS="${EVAL_COOLDOWN_SECONDS:-60}"

log() { printf '\n==> %s\n' "$*"; }
stamp() { date -u +%Y%m%dT%H%M%SZ; }

require_evalset() {
  if [[ ! -f eval/harvest.evalset.json ]]; then
    echo "eval/harvest.evalset.json not found. Run scripts/01_generate_dataset.sh and scripts/01_freeze_dataset.sh first." >&2
    exit 1
  fi
}
