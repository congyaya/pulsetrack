#!/usr/bin/env bash
# One-click API test runner: executes ONLY the API_tests/ suite, prints per-case
# results with failure reasons, and ends with a total/passed/failed summary.
# Exits non-zero if any test fails. Runnable on the host or inside the container.
#
# The API suite runs in its own pytest process (a single conftest.py in scope),
# which keeps `from conftest import ...` resolution deterministic regardless of
# collection order.
set -uo pipefail

# This script lives in repo/API_tests/; run from the repo root so pytest finds
# the project configuration and the pulsetrack package.
cd "$(dirname "$0")/.."

# Prefer an isolated, ephemeral instance dir so tests never touch real data.
PT_INSTANCE_DIR="$(mktemp -d 2>/dev/null)"
if [ -z "$PT_INSTANCE_DIR" ]; then
  PT_INSTANCE_DIR="/tmp/pulsetrack_api_test_instance"
  mkdir -p "$PT_INSTANCE_DIR"
fi
export PT_INSTANCE_DIR
export PT_LOG_LEVEL="${PT_LOG_LEVEL:-WARNING}"

PY="${PYTHON:-python3}"

echo "=================================================================="
echo " PulseTrack API test suite"
echo " API_tests/   (python: $($PY --version 2>&1))"
echo "=================================================================="

# -v gives readable per-case PASS/FAIL lines; -r fEx summarizes failures/errors.
"$PY" -m pytest API_tests -v -r fEx
STATUS=$?

echo "=================================================================="
if [ "$STATUS" -eq 0 ]; then
  echo " RESULT: ALL API TESTS PASSED"
else
  echo " RESULT: FAILURES DETECTED (see per-case reasons above)"
fi
echo "=================================================================="

# Clean up the throwaway instance directory. The test exit code is already
# captured in STATUS above, so cleanup never masks a test failure.
rm -rf "$PT_INSTANCE_DIR" 2>/dev/null

exit "$STATUS"
