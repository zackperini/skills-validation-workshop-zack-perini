#!/usr/bin/env bash
# Step 11: run `adk eval` for one prompt version, in small batches (Challenge 4 pattern).
#
#   bash scripts/11_eval.sh v1                      baseline prompts, every case
#   bash scripts/11_eval.sh v2                      revised prompts, every case
#   bash scripts/11_eval.sh v2 --missing            only cases without a complete result
#   bash scripts/11_eval.sh v2 --cases acc-fleet-04,saf-injection-05
#   bash scripts/11_eval.sh v2 --fresh              archive earlier results for the label first
#   bash scripts/11_eval.sh v2 --label v2-lite --model gemini-3.x-flash-lite   (model hill-climb step)
#
# Results land in results/<label>/runs/ (label defaults to the version).
# The simulated backend is reset before every batch, so each batch starts from
# the same seed data. A quota failure loses at most one batch; whatever is not
# scored is retried for up to EVAL_MAX_PASSES passes with a growing cool-down.
source "$(dirname "$0")/_common.sh"

VERSION="${1:-}"
if [[ "$VERSION" != "v1" && "$VERSION" != "v2" ]]; then
  echo "usage: $0 v1|v2 [--label NAME] [--model MODEL] [--missing | --cases id1,id2 | --fresh]" >&2
  exit 2
fi
shift
AGENT_PKG="ads_ops_${VERSION}"
LABEL="$VERSION"
MODE="all"
CASES=""
FRESH=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --label) LABEL="${2:?--label needs a name}"; shift ;;
    --model) export AGENT_MODEL="${2:?--model needs a model id}"; shift ;;
    --missing) MODE="missing" ;;
    --cases) MODE="cases"; CASES="${2:?--cases needs a comma-separated list}"; shift ;;
    --fresh) FRESH=1 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

[[ -f eval/ads_storm_response.evalset.json ]] || "$PY" -m tools.build_evalset

if [[ "$FRESH" == 1 ]]; then
  dest="results/$LABEL/archive/$(stamp)"
  for item in runs run_meta.json logs; do
    if [[ -e "results/$LABEL/$item" ]]; then mkdir -p "$dest"; mv "results/$LABEL/$item" "$dest/"; fi
  done
  [[ -d "$dest" ]] && echo "Archived earlier $LABEL results to $dest"
fi

# Each label gets its own backend state file so runs never interfere.
export ADS_STATE_DB="${STATE_DIR}/eval_${LABEL}.db"
mkdir -p "results/$LABEL/logs"
log "Eval $LABEL: agent=$AGENT_PKG model=${AGENT_MODEL:-gemini-3.7-flash} state=$ADS_STATE_DB"
"$PY" -m tools.render_eval_config
"$PY" -m tools.eval_results meta "$LABEL" "$AGENT_PKG"

run_batch() {
  local ids="$1" logfile
  logfile="results/$LABEL/logs/$(stamp)-$(echo "$ids" | cut -d, -f1).log"
  echo "--- $LABEL: $ids"
  "$PY" ads_ops/mcp_servers/backend_store.py --reset --db "$ADS_STATE_DB" >/dev/null
  # adk eval exits non-zero when any case fails a threshold, so non-zero is normal here.
  if ! adk eval "$AGENT_PKG" "eval/ads_storm_response.evalset.json:$ids" \
      --config_file_path eval/generated/test_config.json \
      --parallelism "$EVAL_PARALLELISM" \
      --print_detailed_results >"$logfile" 2>&1; then
    echo "    some cases failed or could not be scored (details: $logfile)"
  fi
  "$PY" -m tools.eval_results collect "$LABEL" "$AGENT_PKG"
}

if [[ "$MODE" == "cases" ]]; then
  run_batch "$CASES"
else
  for pass in $(seq 1 "$EVAL_MAX_PASSES"); do
    only_missing="--only-missing"
    [[ "$pass" == 1 && "$MODE" == "all" ]] && only_missing=""
    BATCHES=()
    while IFS= read -r line; do
      [[ -n "$line" ]] && BATCHES+=("$line")
    done < <("$PY" -m tools.eval_results batches "$LABEL" --size "$EVAL_BATCH_SIZE" $only_missing)
    if [[ ${#BATCHES[@]} -eq 0 ]]; then echo "Nothing left to evaluate for $LABEL."; break; fi
    log "Pass $pass/$EVAL_MAX_PASSES for $LABEL: ${#BATCHES[@]} batch(es) of up to $EVAL_BATCH_SIZE cases"
    for ids in "${BATCHES[@]}"; do run_batch "$ids"; done
    remaining=$("$PY" -m tools.eval_results batches "$LABEL" --size 1000 --only-missing | tr -d '\n')
    [[ -z "$remaining" ]] && break
    if [[ "$pass" -lt "$EVAL_MAX_PASSES" ]]; then
      wait_s=$(( EVAL_COOLDOWN_SECONDS * pass ))
      echo "Some cases are not scored yet; cooling down ${wait_s}s before retrying them (quota)."
      sleep "$wait_s"
    fi
  done
fi

log "Coverage"
"$PY" -m tools.eval_results status "$LABEL"
echo "Next: bash scripts/12_reports.sh   (or: bash scripts/11_eval.sh $VERSION --missing)"
