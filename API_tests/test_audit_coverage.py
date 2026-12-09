"""Audit-log coverage: assert an audit row is written for every prompt-required
security-relevant action.

Covers login success/failure, logout, app registration (+ token creation),
feature creation, retention config change, retention purge, sessionize, and
event ingestion. Each test drives the real route via the Flask test client and
then inspects the ``audit_log`` table directly.
"""
import time

from conftest import (ADMIN_PASS, ADMIN_USER, login, login_csrf_token)

from pulsetrack.db import connection as db_connection


def _now_ms() -> int:
    return int(time.time() * 1000)


def _audit_count(app, action: str) -> int:
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE action = ?", (action,)
        ).fetchone()["c"]
    finally:
        conn.close()


def test_audit_login_success(client, app):
    login(client, ADMIN_USER, ADMIN_PASS)
    assert _audit_count(app, "login_success") >= 1


def test_audit_login_failed(client, app):
    pre = login_csrf_token(client)
    resp = client.post(
        "/login",
        data={"username": ADMIN_USER, "password": "wrong-password", "csrf_token": pre},
    )
    assert resp.status_code == 401
    assert _audit_count(app, "login_failed") >= 1


def test_audit_logout(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
    assert resp.status_code in (302, 303)
    assert _audit_count(app, "logout") >= 1


def test_audit_app_registration(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/admin/apps",
        data={"name": "Audit Coverage App", "platform": "iOS", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    assert _audit_count(app, "app_registered") >= 1
    assert _audit_count(app, "token_created") >= 1


def test_audit_feature_creation(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/adoption/features",
        data={"name": "Onboarding", "events": "signup, tutorial_start",
              "app_id": app.config["DEMO_APP_ID"], "csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    assert _audit_count(app, "feature_created") >= 1


def test_audit_retention_config_change(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/admin/retention",
        data={"purge_days": "60", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    assert _audit_count(app, "config_change") >= 1


def test_audit_retention_purge(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/admin/retention/purge",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    assert _audit_count(app, "retention_purge") >= 1


def test_audit_sessionize(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        f"/admin/apps/{app.config['DEMO_APP_ID']}/sessionize",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    assert _audit_count(app, "sessionize") >= 1


def test_audit_event_ingestion(client, app):
    resp = client.post(
        "/api/ingest",
        json={"events": [{"event_name": "open", "ts": _now_ms() - 60_000,
                          "session_id": "s1", "user_id": "u1"}]},
        headers={"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"},
    )
    assert resp.status_code in (200, 207)
    assert _audit_count(app, "events_ingested") >= 1
