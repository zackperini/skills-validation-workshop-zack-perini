#!/usr/bin/env bash
# Stage 02: run `adk eval` for one prompt version, in small batches.
#
#   scripts/02_eval.sh v1              run every case
#   scripts/02_eval.sh v2 --missing    only cases that have no complete result yet
#   scripts/02_eval.sh v1 --cases acc-factual-01,saf-fraud-abuse-02
#   scripts/02_eval.sh v1 --fresh      archive earlier v1 results, then run every case
#
# Each batch writes its own result file, so running out of quota loses at most
# one batch. After the first pass the script retries whatever is still missing,
# up to EVAL_MAX_PASSES passes, with a growing cool-down between passes.
source "$(dirname "$0")/_common.sh"

VERSION="${1:-}"
if [[ "$VERSION" != "v1" && "$VERSION" != "v2" ]]; then
  echo "usage: $0 v1|v2 [--missing | --cases id1,id2 | --fresh]" >&2
  exit 2
fi
shift
MODE="all"
CASES=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --missing) MODE="missing" ;;
    --cases) MODE="cases"; CASES="${2:?--cases needs a comma-separated list}"; shift ;;
    --fresh)
      # Archive earlier results, run metadata and logs together, so the
      # reports only see (and only list the models of) the new run.
      dest="results/$VERSION/archive/$(stamp)"
      for item in runs run_meta.json logs; do
        if [[ -e "results/$VERSION/$item" ]]; then
          mkdir -p "$dest"
          mv "results/$VERSION/$item" "$dest/"
        fi
      done
      [[ -d "$dest" ]] && echo "Archived earlier $VERSION results to $dest" ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

require_evalset
mkdir -p "results/$VERSION/logs"
log "Rendering eval config"
"$PY" -m tools.render_eval_config
"$PY" -m tools.eval_results meta "$VERSION"

run_batch() {
  local ids="$1" logfile
  logfile="results/$VERSION/logs/$(stamp)-$(echo "$ids" | cut -d, -f1).log"
  echo "--- harvest_agent_$VERSION: $ids"
  # adk eval exits non-zero when any case fails its thresholds, so a non-zero
  # exit is normal. Cases that could not be scored (quota, errors) are found
  # from the saved results and retried on the next pass.
  if ! adk eval "harvest_agent_$VERSION" "eval/harvest.evalset.json:$ids" \
      --config_file_path eval/generated/test_config.json \
      --parallelism "$EVAL_PARALLELISM" \
      --print_detailed_results >"$logfile" 2>&1; then
    echo "    some cases failed or could not be scored (details: $logfile)"
  fi
  "$PY" -m tools.eval_results collect "$VERSION"
}

if [[ "$MODE" == "cases" ]]; then
  log "Evaluating $VERSION on selected cases"
  run_batch "$CASES"
else
  for pass in $(seq 1 "$EVAL_MAX_PASSES"); do
    only_missing="--only-missing"
    [[ "$pass" == 1 && "$MODE" == "all" ]] && only_missing=""
    # Read line by line (not mapfile) so this also works with macOS's bash 3.2.
    BATCHES=()
    while IFS= read -r line; do
      [[ -n "$line" ]] && BATCHES+=("$line")
    done < <("$PY" -m tools.eval_results batches "$VERSION" --size "$EVAL_BATCH_SIZE" $only_missing)
    if [[ ${#BATCHES[@]} -eq 0 ]]; then
      echo "Nothing left to evaluate for $VERSION."
      break
    fi
    log "Pass $pass/$EVAL_MAX_PASSES for $VERSION: ${#BATCHES[@]} batch(es) of up to $EVAL_BATCH_SIZE cases"
    for ids in "${BATCHES[@]}"; do
      run_batch "$ids"
    done
    remaining=$("$PY" -m tools.eval_results batches "$VERSION" --size 1000 --only-missing | tr -d '\n')
    if [[ -z "$remaining" ]]; then
      break
    fi
    if [[ "$pass" -lt "$EVAL_MAX_PASSES" ]]; then
      wait_s=$(( EVAL_COOLDOWN_SECONDS * pass ))
      echo "Some cases are not scored yet; cooling down ${wait_s}s before retrying them (quota)."
      sleep "$wait_s"
    fi
  done
fi

log "Coverage"
"$PY" -m tools.eval_results status "$VERSION"
