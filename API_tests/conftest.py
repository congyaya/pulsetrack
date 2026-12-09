"""Shared fixtures for the API suite.

Boots a real Flask application (via the app factory) against an ephemeral
instance directory, seeds a bootstrap admin + demo app, and exposes the Flask
test client plus helpers for authenticated requests and CSRF handling.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config import Config  # noqa: E402
from pulsetrack import create_app  # noqa: E402
from pulsetrack.db import connection as db_connection  # noqa: E402
from pulsetrack.db.seed import seed  # noqa: E402
from pulsetrack.security import passwords  # noqa: E402

ADMIN_USER = "admin"
ADMIN_PASS = "ChangeMe123!"
ANALYST_USER = "analyst"
ANALYST_PASS = "AnalystPass1"


@pytest.fixture()
def app(tmp_path):
    instance = tmp_path / "instance"
    instance.mkdir()

    class TestConfig(Config):
        INSTANCE_DIR = str(instance)
        DB_PATH = str(instance / "pulsetrack.db")
        KEY_PATH = str(instance / "pulsetrack.key")
        EXPORT_DIR = str(tmp_path / "exports")
        SECRET_KEY = "test-secret"
        SEED_DEMO = True
        TESTING = True
        # Keep limits deterministic for tests.
        RATE_LIMIT_PER_MINUTE = 120
        BLACKLIST_MINUTES = 5

    cfg = TestConfig()
    application = create_app(cfg)

    # Seed admin + demo app + analyst (the analyst is provisioned by seed() when
    # demo seeding is on, using the same default credentials asserted here).
    conn = db_connection.connect(cfg.DB_PATH)
    try:
        result = seed(conn, ADMIN_USER, ADMIN_PASS, seed_demo=True,
                      default_retention_days=90,
                      analyst_user=ANALYST_USER, analyst_password=ANALYST_PASS)
        # Resolve the demo app id + a fresh SDK token for ingest tests.
        app_row = conn.execute(
            "SELECT id FROM apps WHERE name = 'Demo Mobile App'"
        ).fetchone()
        from pulsetrack.services import apps as apps_svc
        token = apps_svc.create_token(conn, app_row["id"])
        conn.commit()
        application.config["DEMO_APP_ID"] = app_row["id"]
        application.config["DEMO_TOKEN"] = token["token"]
    finally:
        conn.close()

    return application


@pytest.fixture()
def client(app):
    return app.test_client()


def _csrf_from_html(html: str) -> str:
    # The login page and forms embed the CSRF token in a meta tag / hidden input.
    marker = 'name="csrf-token" content="'
    i = html.find(marker)
    if i == -1:
        return ""
    start = i + len(marker)
    return html[start:html.find('"', start)]


def login_csrf_token(client):
    """Fetch the pre-auth CSRF token rendered into the login form."""
    page = client.get("/login")
    return _csrf_from_html(page.get_data(as_text=True))


def login(client, username, password):
    """Log in and return the CSRF token for subsequent state-changing calls."""
    pre = login_csrf_token(client)
    resp = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": pre},
        follow_redirects=False,
    )
    # After login the dashboard page carries the CSRF token in its meta tag.
    page = client.get("/")
    return _csrf_from_html(page.get_data(as_text=True)), resp


@pytest.fixture()
def admin_csrf(client):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    return csrf


@pytest.fixture()
def analyst_csrf(client):
    csrf, _ = login(client, ANALYST_USER, ANALYST_PASS)
    return csrf
