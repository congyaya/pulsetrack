"""Central configuration for the PulseTrack platform.

All values are read from environment variables with safe, self-contained
defaults so the platform boots cleanly with zero external configuration
(required for the one-command `docker compose up` launch). No machine-specific
absolute paths or host environment assumptions are baked in.
"""
from __future__ import annotations

import os

# Repository / instance paths -------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.environ.get("PT_INSTANCE_DIR", os.path.join(BASE_DIR, "instance"))
EXPORT_DIR = os.environ.get("PT_EXPORT_DIR", os.path.join(BASE_DIR, "exports"))


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    """Runtime configuration. Instantiated once per process in create_app()."""

    # Paths
    INSTANCE_DIR = INSTANCE_DIR
    EXPORT_DIR = EXPORT_DIR
    DB_PATH = os.environ.get("PT_DB_PATH", os.path.join(INSTANCE_DIR, "pulsetrack.db"))
    KEY_PATH = os.environ.get("PT_KEY_PATH", os.path.join(INSTANCE_DIR, "pulsetrack.key"))
    SCHEMA_PATH = os.path.join(BASE_DIR, "pulsetrack", "db", "schema.sql")

    # Server. The WSGI server binds to the loopback interface by default so a
    # bare `python run.py` is not exposed on all interfaces. For the container
    # (which is network-isolated and only published to the host's loopback by
    # docker-compose) set PT_BIND_HOST=0.0.0.0 explicitly.
    HOST = os.environ.get("PT_BIND_HOST", "127.0.0.1")
    PORT = _int("PT_PORT", 8000)

    # Flask signed-cookie secret (used only for short-lived flash messages;
    # primary auth uses server-side web_sessions). Generated per-process if
    # unset so a fresh deployment still boots cleanly.
    SECRET_KEY = os.environ.get("PT_SECRET", os.urandom(32).hex())

    # Bootstrap admin (seeded on first boot only)
    BOOTSTRAP_ADMIN_USER = os.environ.get("PT_ADMIN_USER", "admin")
    BOOTSTRAP_ADMIN_PASSWORD = os.environ.get("PT_ADMIN_PASSWORD", "ChangeMe123!")
    # Bootstrap analyst (read-only Analyst role). Provisioned at startup like the
    # bootstrap admin, controlled by its own PT_SEED_ANALYST flag and independent
    # of demo seeding, so a non-demo deployment still gets a usable analyst login.
    BOOTSTRAP_ANALYST_USER = os.environ.get("PT_ANALYST_USER", "analyst")
    BOOTSTRAP_ANALYST_PASSWORD = os.environ.get("PT_ANALYST_PASSWORD", "AnalystPass1")
    SEED_ANALYST = _bool("PT_SEED_ANALYST", True)
    SEED_DEMO = _bool("PT_SEED_DEMO", True)

    # Security policy ---------------------------------------------------------
    PASSWORD_MIN_LENGTH = 8
    MAX_FAILED_LOGINS = 5
    LOCKOUT_MINUTES = 15

    # Web-auth cookie: our server-side session id. This MUST be distinct from
    # Flask's reserved SESSION_COOKIE_NAME (which names Flask's own signed
    # session cookie); otherwise writing to ``flask.session`` would overwrite
    # the auth cookie and log the user out.
    AUTH_COOKIE_NAME = "pt_session"
    # Flask's signed-session cookie. Used only for the one-time token-reveal
    # flash on the admin page. Deliberately a different name from AUTH_COOKIE_NAME.
    SESSION_COOKIE_NAME = "pt_flash"
    SESSION_TTL_HOURS = _int("PT_SESSION_TTL_HOURS", 12)
    # Config-driven Secure flag. Defaults off because the canonical deployment is
    # plain HTTP on loopback (air-gapped, no TLS); set PT_COOKIE_SECURE=1 when a
    # TLS-terminating reverse proxy is placed in front. Applies to both our auth
    # cookie and Flask's signed flash cookie.
    SESSION_COOKIE_SECURE = _bool("PT_COOKIE_SECURE", False)
    # SameSite=Lax on Flask's signed flash cookie (our auth cookie sets this
    # explicitly in auth/routes.py). Mitigates cross-site request forgery.
    SESSION_COOKIE_SAMESITE = "Lax"

    # Rate limiting
    RATE_LIMIT_PER_MINUTE = _int("PT_RATE_LIMIT", 120)
    BLACKLIST_MINUTES = _int("PT_BLACKLIST_MINUTES", 5)

    # Ingestion
    MAX_BATCH_SIZE = 2000
    MAX_PROPERTIES = 50
    MAX_EVENT_NAME_LEN = 128
    # Anomaly compensation window: events outside [epoch_floor, now+skew] flagged.
    CLOCK_SKEW_MS = _int("PT_CLOCK_SKEW_MS", 5 * 60 * 1000)
    EPOCH_FLOOR_MS = 946684800000  # 2000-01-01T00:00:00Z

    # Sessionization
    SESSION_INACTIVITY_MS = 30 * 60 * 1000  # 30 minutes

    # Analytics
    DASHBOARD_WINDOWS = (7, 14, 30)
    TOP_EVENTS_LIMIT = 20
    MAX_FUNNEL_STEPS = 10
    COHORT_DAYS = 14

    # Export
    EXPORT_MAX_ROWS = 50000

    # Retention
    RETENTION_CHOICES = (30, 60, 90, 180)
    DEFAULT_RETENTION_DAYS = _int("PT_RETENTION_DAYS", 90)

    # Logging
    LOG_LEVEL = os.environ.get("PT_LOG_LEVEL", "INFO")
