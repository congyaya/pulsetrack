"""Replay route GET /replay/session: view-tier masking (analyst vs admin),
chronological ordering, 12-hour timestamps, and missing-session handling."""
import time

from conftest import (ADMIN_PASS, ADMIN_USER, ANALYST_PASS, ANALYST_USER,
                      login)

from pulsetrack.db import connection as db_connection

USER_ID = "user-12345"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ingest_session(client, app):
    """Ingest three ordered events for one user, forming a single session."""
    base = _now_ms() - 10 * 60_000
    events = [
        {"event_name": "app_open", "ts": base, "session_id": "s1",
         "user_id": USER_ID, "device_model": "Pixel 8 Pro"},
        {"event_name": "view_item", "ts": base + 60_000, "session_id": "s1",
         "user_id": USER_ID, "device_model": "Pixel 8 Pro"},
        {"event_name": "checkout", "ts": base + 120_000, "session_id": "s1",
         "user_id": USER_ID, "device_model": "Pixel 8 Pro"},
    ]
    resp = client.post(
        "/api/ingest", json={"events": events},
        headers={"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"},
    )
    assert resp.status_code == 200
    return _session_key(app)


def _session_key(app) -> str:
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        row = conn.execute(
            "SELECT session_key FROM sessions WHERE app_id = ? ORDER BY started_at DESC",
            (app.config["DEMO_APP_ID"],),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None, "expected a stitched session"
    return row["session_key"]


def _session_url(app, key):
    return f"/replay/session?app_id={app.config['DEMO_APP_ID']}&session_key={key}"


def test_admin_sees_unmasked_and_ordered(client, app):
    key = _ingest_session(client, app)
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.get(_session_url(app, key))
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Admin (full tier) sees the raw user id and device model.
    assert USER_ID in body
    assert "Pixel 8 Pro" in body
    # Chronological ordering: app_open precedes view_item precedes checkout.
    assert body.index("app_open") < body.index("view_item") < body.index("checkout")


def test_analyst_sees_masked(client, app):
    key = _ingest_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.get(_session_url(app, key))
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Analyst (restricted tier) never sees the raw user id; masking applied.
    assert USER_ID not in body
    assert "•" in body


def test_twelve_hour_timestamp_rendered(client, app):
    key = _ingest_session(client, app)
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.get(_session_url(app, key))
    body = resp.get_data(as_text=True)
    # 12-hour clock renders an AM/PM marker in the timeline.
    assert ("AM" in body) or ("PM" in body)


def test_missing_session_returns_404(client, app):
    _ingest_session(client, app)
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.get(_session_url(app, "00000000000000000000000000000000"))
    assert resp.status_code == 404
