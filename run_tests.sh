#!/usr/bin/env bash
# One-click test runner: executes BOTH the unit and API suites, prints per-case
# results with failure reasons, and ends with a total/passed/failed summary.
# Exits non-zero if any test fails. Runnable on the host or inside the container.
set -uo pipefail

cd "$(dirname "$0")"

# Prefer an isolated, ephemeral instance dir so tests never touch real data.
PT_INSTANCE_DIR="$(mktemp -d 2>/dev/null)"
if [ -z "$PT_INSTANCE_DIR" ]; then
  PT_INSTANCE_DIR="/tmp/pulsetrack_test_instance"
  mkdir -p "$PT_INSTANCE_DIR"
fi
export PT_INSTANCE_DIR
export PT_LOG_LEVEL="${PT_LOG_LEVEL:-WARNING}"

PY="${PYTHON:-python3}"

echo "=================================================================="
echo " PulseTrack test suite"
echo " unit_tests/ + API_tests/   (python: $($PY --version 2>&1))"
echo "=================================================================="

# -v gives readable per-case PASS/FAIL lines; -r fEx summarizes failures/errors.
#
# Run the two suites in SEPARATE pytest processes. Both suites ship a same-named
# top-level conftest.py and neither directory has an __init__.py; collecting them
# in a single process makes the API tests' `from conftest import ...` resolve in
# a collection-order-dependent way (it can bind to unit_tests/conftest.py and
# raise ImportError). A process per suite gives each a clean module table and
# deterministic, order-independent conftest resolution. All tests still run.
echo "------------------------------------------------------------------"
echo " unit_tests/"
echo "------------------------------------------------------------------"
"$PY" -m pytest unit_tests -v -r fEx
UNIT_STATUS=$?

echo "------------------------------------------------------------------"
echo " API_tests/"
echo "------------------------------------------------------------------"
"$PY" -m pytest API_tests -v -r fEx
API_STATUS=$?

if [ "$UNIT_STATUS" -eq 0 ] && [ "$API_STATUS" -eq 0 ]; then
  STATUS=0
else
  STATUS=1
fi

echo "=================================================================="
if [ "$STATUS" -eq 0 ]; then
  echo " RESULT: ALL TESTS PASSED"
else
  echo " RESULT: FAILURES DETECTED (see per-case reasons above)"
fi
echo "=================================================================="

# Clean up the throwaway instance directory. The test exit code is already
# captured in STATUS above, so cleanup never masks a test failure.
rm -rf "$PT_INSTANCE_DIR" 2>/dev/null

exit "$STATUS"
