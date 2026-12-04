#!/usr/bin/env bash
# Runs every stage in order. Each stage can also be run on its own, which is
# the better choice when a model is short on quota: rerun just the stage that
# stopped (scripts/02_eval.sh v2 --missing, for example).
#
# The dataset review step is interactive, so this script expects
# eval/harvest.evalset.json to exist already unless you pass --with-dataset,
# which freezes Gemini's draft without a review.
source "$(dirname "$0")/_common.sh"
HERE="$(dirname "$0")"

if [[ "${1:-}" == "--with-dataset" ]]; then
  "$HERE/01_generate_dataset.sh"
  "$HERE/01_freeze_dataset.sh"
fi
"$HERE/02_eval.sh" v1
"$HERE/02_eval.sh" v2
"$HERE/03_tests.sh" all || echo "Some tests failed; the test report will show which."
"$HERE/04_reports.sh"
