"""Application factory for the PulseTrack Analytics Platform.

Wires together configuration, the database layer, security middleware
(correlation id -> principal resolution -> rate limiting -> CSRF), error
handlers, and the feature blueprints. ``docker compose up`` invokes
``run.py`` which calls :func:`create_app`.
"""
from __future__ import annotations

import logging
import uuid

from flask import Flask, g, request

from config import Config
from .db import connection as db_connection
from .db.migrate import ensure_database
from .errors import ApiError, register_error_handlers
from .extensions import init_crypto
from .logging_config import configure_logging
from .security import csrf as csrf_lib
from .security import ratelimit

logger = logging.getLogger("pulsetrack")

# Methods that mutate state require CSRF protection for cookie principals.
_CSRF_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def create_app(config: Config | None = None) -> Flask:
    cfg = config or Config()
    configure_logging(cfg.LOG_LEVEL)

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(cfg)

    # Ensure storage exists and crypto key is loaded before serving.
    ensure_database(cfg.DB_PATH, cfg.SCHEMA_PATH)
    init_crypto(cfg.KEY_PATH)

    db_connection.init_app(app)
    register_error_handlers(app)
    _register_middleware(app, cfg)
    _register_context(app)
    _register_blueprints(app)

    @app.get("/healthz")
    def healthz():
        # Lightweight readiness probe used by the Docker healthcheck.
        db_connection.get_db().execute("SELECT 1")
        return {"status": "ok"}

    logger.info("PulseTrack application initialised (db=%s)", cfg.DB_PATH)
    return app


def _register_middleware(app: Flask, cfg: Config) -> None:
    from .auth.decorators import resolve_principal

    @app.before_request
    def _before():
        # 1) Correlation id for end-to-end tracing.
        g.correlation_id = request.headers.get("X-Correlation-Id") or uuid.uuid4().hex

        # 2) Resolve the principal (cookie user or bearer SDK token).
        resolve_principal()

        # 3) Rate limiting + blacklist for API routes.
        if request.path.startswith("/api/"):
            conn = db_connection.get_db()
            principal = g.principal
            if principal and principal.get("kind") == "sdk":
                key = f"token:{principal['token_id']}"
            else:
                key = f"ip:{request.remote_addr}"
            allowed = ratelimit.check_and_increment(
                conn, key, cfg.RATE_LIMIT_PER_MINUTE, cfg.BLACKLIST_MINUTES
            )
            if not allowed:
                logger.warning("rate_limited principal=%s corr=%s", key, g.correlation_id)
                raise ApiError(429, "Rate limit exceeded; temporarily blocked")

        # 4) CSRF for state-changing browser (cookie) requests. SDK exempt.
        if request.method in _CSRF_METHODS:
            principal = g.principal
            is_sdk = principal and principal.get("kind") == "sdk"
            if not is_sdk:
                _enforce_csrf()

    @app.after_request
    def _after(response):
        response.headers["X-Correlation-Id"] = getattr(g, "correlation_id", "-")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response


def _register_context(app: Flask) -> None:
    """Inject CSRF token and current-user context into all templates."""
    from .auth.decorators import current_user
    from .security.csrf import make_token

    @app.context_processor
    def _inject():
        user = current_user()
        csrf_token = ""
        if user:
            csrf_token = make_token(user["csrf_secret"], user["session_id"])
        return {"current_user": user, "csrf_token": csrf_token}


def _enforce_csrf() -> None:
    principal = g.principal
    if not principal or principal.get("kind") != "user":
        # No session -> cannot validate; let auth decorators reject with 401.
        return
    token = request.headers.get(csrf_lib.CSRF_HEADER) or request.form.get(csrf_lib.CSRF_FIELD)
    if not csrf_lib.verify_token(principal["csrf_secret"], principal["session_id"], token or ""):
        raise ApiError(403, "Invalid or missing CSRF token")


def _register_blueprints(app: Flask) -> None:
    from .auth.routes import bp as auth_bp
    from .blueprints.dashboard.routes import bp as dashboard_bp
    from .blueprints.funnels.routes import bp as funnels_bp
    from .blueprints.adoption.routes import bp as adoption_bp
    from .blueprints.replay.routes import bp as replay_bp
    from .blueprints.cohorts.routes import bp as cohorts_bp
    from .blueprints.exports.routes import bp as exports_bp
    from .blueprints.admin.routes import bp as admin_bp
    from .blueprints.ingest.routes import bp as ingest_bp

    for bp in (auth_bp, dashboard_bp, funnels_bp, adoption_bp, replay_bp,
               cohorts_bp, exports_bp, admin_bp, ingest_bp):
        app.register_blueprint(bp)
