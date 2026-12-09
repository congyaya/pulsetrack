# PulseTrack Analytics Platform - air-gapped container image.
#
# Multi-stage build. All Python dependencies install OFFLINE from the vendored
# wheelhouse (vendor/wheels/); no network access is required at build or run
# time. `docker compose up --build` is the canonical launch path.

ARG PYTHON_BASE_IMAGE=python:3.12-slim

# ---- Builder stage: assemble an offline virtualenv from the wheelhouse -------
FROM ${PYTHON_BASE_IMAGE} AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_INDEX=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# Copy only what is needed to resolve dependencies first (better layer caching).
COPY requirements.txt ./
COPY vendor/wheels /wheels

# Build an isolated venv populated entirely from local wheels.
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-index --find-links=/wheels --upgrade pip || true
RUN /opt/venv/bin/pip install --no-index --find-links=/wheels -r requirements.txt

# ---- Runtime stage: minimal image carrying the venv + app code ---------------
FROM ${PYTHON_BASE_IMAGE} AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PT_INSTANCE_DIR=/app/instance \
    PT_EXPORT_DIR=/app/exports \
    PT_PORT=8000

# Non-root runtime user.
RUN useradd --create-home --uid 10001 pulse

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY . /app

# Writable runtime dirs for the SQLite DB, key, and CSV exports.
RUN mkdir -p /app/instance /app/exports \
    && chmod +x scripts/entrypoint.sh \
    && chown -R pulse:pulse /app

USER pulse

EXPOSE 8000

# Lightweight readiness probe (no external tools; uses stdlib only).
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status==200 else 1)"

ENTRYPOINT ["scripts/entrypoint.sh"]
