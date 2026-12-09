#!/usr/bin/env sh
# Container entrypoint: prepare storage, seed bootstrap data, then serve.
#
# Idempotent and offline. No network access is required at runtime; all Python
# dependencies were installed from the vendored wheelhouse at image build time.
set -eu

echo "[entrypoint] Preparing instance directory and database..."
python scripts/create_admin.py

echo "[entrypoint] Starting waitress WSGI server..."
exec python run.py
