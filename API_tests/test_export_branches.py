"""Per-branch coverage for ``GET /exports/<report>.csv``.

The existing export suite only exercised ``top_events`` and the unknown-report
404 path. This file drives each remaining dispatch branch in
``exports/routes.py`` (dau, sessions, cohorts, dashboard, funnel, adoption,
replay), seeding the minimal data each one needs and asserting HTTP 200, the
``text/csv`` content type, and the expected header (and a sensible first data
row where one is produced). The 50k-cap and unknown-report tests live in
``test_export.py`` and are intentionally left untouched.
"""
import time

from conftest import (ADMIN_PASS, ADMIN_USER, ANALYST_PASS, ANALYST_USER,
                      login)

from pulsetrack.db import connection as db_connection

USER_ID = "export-user-1"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ingest(client, app, events):
    resp = client.post(
        "/api/ingest", json={"events": events},
        headers={"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"},
    )
    assert resp.status_code in (200, 207)
    return resp


def _seed_session(client, app):
    """Ingest an ordered three-event session for one user (recent window)."""
    base = _now_ms() - 10 * 60_000
    _ingest(client, app, [
        {"event_name": "app_open", "ts": base, "session_id": "es1",
         "user_id": USER_ID, "screen_name": "Home", "device_model": "Pixel 8"},
        {"event_name": "signup", "ts": base + 60_000, "session_id": "es1",
         "user_id": USER_ID, "screen_name": "Signup", "device_model": "Pixel 8"},
        {"event_name": "checkout", "ts": base + 120_000, "session_id": "es1",
         "user_id": USER_ID, "screen_name": "Cart", "device_model": "Pixel 8"},
    ])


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


def _create_feature(client, app, name="Onboarding", events="signup, checkout"):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/adoption/features",
        data={"name": name, "events": events,
              "app_id": app.config["DEMO_APP_ID"], "csrf_token": csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        fid = conn.execute(
            "SELECT id FROM features WHERE name = ?", (name,)
        ).fetchone()["id"]
    finally:
        conn.close()
    return fid


def _get_csv(client, url):
    resp = client.get(url)
    assert resp.status_code == 200, f"{url} -> {resp.status_code}"
    assert "text/csv" in resp.headers["Content-Type"]
    return resp.get_data(as_text=True)


def _app_id(app):
    return app.config["DEMO_APP_ID"]


# --- dau ---------------------------------------------------------------------

def test_export_dau(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    body = _get_csv(client, f"/exports/dau.csv?app_id={_app_id(app)}&window=30")
    assert body.splitlines()[0] == "day,dau"


# --- sessions ----------------------------------------------------------------

def test_export_sessions(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    body = _get_csv(client, f"/exports/sessions.csv?app_id={_app_id(app)}&window=30")
    assert body.splitlines()[0] == "day,sessions"


# --- cohorts -----------------------------------------------------------------

def test_export_cohorts(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    body = _get_csv(client, f"/exports/cohorts.csv?app_id={_app_id(app)}")
    header = body.splitlines()[0]
    # Header is "cohort,size,day_1,...,day_N".
    assert header.startswith("cohort,size,day_1")


# --- dashboard ---------------------------------------------------------------

def test_export_dashboard(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    body = _get_csv(client, f"/exports/dashboard.csv?app_id={_app_id(app)}&window=7")
    lines = body.splitlines()
    assert lines[0] == "metric,value"
    # The scalar metric rows are emitted in a fixed order.
    assert any(ln.startswith("active_users,") for ln in lines)
    assert any(ln.startswith("window_days,") for ln in lines)


# --- funnel ------------------------------------------------------------------

def test_export_funnel(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    url = (f"/exports/funnel.csv?app_id={_app_id(app)}&window=30"
           "&steps=app_open&steps=signup&steps=checkout")
    body = _get_csv(client, url)
    lines = body.splitlines()
    assert lines[0] == "order,event_name,users_reached,conversion_pct,dropoff_pct"
    # First step reached by our seeded user; conversion of step 1 is 100%.
    assert lines[1].startswith("1,app_open,")


def test_export_funnel_no_steps_header_only(client, app):
    # Without steps the branch returns just the header (an empty funnel export).
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    body = _get_csv(client, f"/exports/funnel.csv?app_id={_app_id(app)}")
    assert body.splitlines()[0] == "order,event_name,users_reached,conversion_pct,dropoff_pct"


# --- adoption ----------------------------------------------------------------

def test_export_adoption(client, app):
    _seed_session(client, app)
    fid = _create_feature(client, app)
    # _create_feature logs in as admin; admin may also export.
    body = _get_csv(
        client, f"/exports/adoption.csv?app_id={_app_id(app)}&feature_id={fid}&window=30"
    )
    assert body.splitlines()[0] == "week,adopters,active_users,adoption_pct"


def test_export_adoption_requires_feature_id(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    # The adoption branch requires feature_id and returns a 400 envelope without it.
    resp = client.get(f"/exports/adoption.csv?app_id={_app_id(app)}")
    assert resp.status_code == 400


# --- replay ------------------------------------------------------------------

def test_export_replay(client, app):
    _seed_session(client, app)
    key = _session_key(app)
    login(client, ADMIN_USER, ADMIN_PASS)
    body = _get_csv(
        client, f"/exports/replay.csv?app_id={_app_id(app)}&session_key={key}"
    )
    lines = body.splitlines()
    assert lines[0] == ("time,event_name,screen_name,platform,device_model,"
                        "os_version,app_version,properties")
    # The seeded session's first event is app_open; admin sees it unmasked.
    assert "app_open" in body


def test_export_replay_requires_session_key(client, app):
    _seed_session(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.get(f"/exports/replay.csv?app_id={_app_id(app)}")
    assert resp.status_code == 400
