#!/usr/bin/env bash
# Stage 03 (bonus): unit and integration tests, with JUnit XML for the test report.
#
#   scripts/03_tests.sh unit          offline, no model calls
#   scripts/03_tests.sh integration   live Gemini calls against v1 and v2
#   scripts/03_tests.sh all           both
#
# Integration tests that fail on quota (429 / RESOURCE_EXHAUSTED) are rerun
# automatically after a pause; other failures are reported as they are.
source "$(dirname "$0")/_common.sh"

WHICH="${1:-all}"
mkdir -p results/tests
status=0

run_unit() {
  log "Unit tests"
  "$PY" -m pytest tests/unit -q \
    --junitxml=results/tests/unit.xml \
    --cov=harvest_core --cov=tools --cov-report=term --cov-report=xml:results/tests/coverage.xml \
    || status=1
}

run_integration() {
  log "Integration tests (live model calls)"
  "$PY" -m pytest tests/integration -q -m integration \
    --junitxml=results/tests/integration.xml \
    --reruns "${TEST_RERUNS:-2}" --reruns-delay "${TEST_RERUN_DELAY:-45}" \
    --only-rerun "RESOURCE_EXHAUSTED|429|UNAVAILABLE|503" \
    || status=1
}

case "$WHICH" in
  unit) run_unit ;;
  integration) run_integration ;;
  all) run_unit; run_integration ;;
  *) echo "usage: $0 unit|integration|all" >&2; exit 2 ;;
esac

echo
echo "JUnit results are in results/tests/. Build the reports with scripts/04_reports.sh."
exit $status
