#!/usr/bin/env bash
# Rebuild the offline wheelhouse on a connected build host.
#
# Downloads platform wheels matching the runtime image (python:3.12-slim,
# manylinux x86_64) into vendor/wheels/ so the Docker build can install
# everything with --no-index (no network at image-build or runtime).
#
# Run this only when bumping pinned versions in requirements.txt.
set -euo pipefail

cd "$(dirname "$0")/.."

DEST="vendor/wheels"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.org/simple}"
mkdir -p "$DEST"

echo "[build_wheelhouse] Downloading wheels into $DEST from $PIP_INDEX_URL ..."
pip download \
  --index-url "$PIP_INDEX_URL" \
  --dest "$DEST" \
  --only-binary=:all: \
  --platform manylinux2014_x86_64 \
  --python-version 312 \
  --implementation cp \
  --abi cp312 \
  -r requirements.txt || \
pip download --index-url "$PIP_INDEX_URL" --dest "$DEST" -r requirements.txt

echo "[build_wheelhouse] Wheelhouse contents:"
ls -1 "$DEST"
echo "[build_wheelhouse] Done. Commit/keep $DEST for offline image builds."
