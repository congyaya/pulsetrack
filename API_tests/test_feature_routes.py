"""Integration coverage for prompt-critical feature routes.

Exercises ``/dashboard/fragment``, ``/funnels/compute``, ``/adoption``,
``/adoption/fragment`` (including the regression for the previously undefined
``app_id`` in the fragment handler), and ``/cohorts`` via the Flask test client.
Each route is covered for success, empty-state, invalid-parameter, and
authorization (admin vs analyst vs unauthenticated) as applicable.
"""
import time

from conftest import (ADMIN_PASS, ADMIN_USER, ANALYST_PASS, ANALYST_USER, login)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ingest(client, app, event_name, user_id="u1", session_id="s1"):
    return client.post(
        "/api/ingest",
        json={"events": [{"event_name": event_name, "ts": _now_ms() - 60_000,
                          "session_id": session_id, "user_id": user_id}]},
        headers={"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"},
    )


# --- /dashboard/fragment -----------------------------------------------------

def test_dashboard_fragment_success(client, app):
    _ingest(client, app, "open")
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.get(f"/dashboard/fragment?app_id={app.config['DEMO_APP_ID']}&window=7")
    assert resp.status_code == 200


def test_dashboard_fragment_invalid_window_falls_back(client, app):
    login(client, ANALYST_USER, ANALYST_PASS)
    # An out-of-range window is coerced to the default window rather than erroring.
    resp = client.get(f"/dashboard/fragment?app_id={app.config['DEMO_APP_ID']}&window=9999")
    assert resp.status_code == 200


def test_dashboard_fragment_requires_auth(client):
    assert client.get("/dashboard/fragment").status_code == 401


def test_dashboard_fragment_analyst_allowed(client, app):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/dashboard/fragment").status_code == 200


# --- /funnels/compute --------------------------------------------------------

def test_funnels_compute_success(client, app):
    _ingest(client, app, "app_open")
    _ingest(client, app, "signup")
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/funnels/compute",
        data={"steps": ["app_open", "signup"], "window": "30",
              "app_id": app.config["DEMO_APP_ID"], "csrf_token": csrf},
    )
    assert resp.status_code == 200


def test_funnels_compute_empty_state(client, app):
    csrf, _ = login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.post(
        "/funnels/compute",
        data={"window": "30", "app_id": app.config["DEMO_APP_ID"], "csrf_token": csrf},
    )
    assert resp.status_code == 200
    # No valid steps -> the empty-state fragment, not a computed funnel.
    body = resp.get_data(as_text=True)
    assert "empty-state" in body
    assert "valid event" in body


def test_funnels_compute_invalid_app_id(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/funnels/compute",
        data={"steps": ["app_open"], "window": "30",
              "app_id": "999999", "csrf_token": csrf},
    )
    assert resp.status_code == 404


def test_funnels_compute_requires_auth(client):
    assert client.post("/funnels/compute", data={"steps": ["x"]}).status_code == 401


def test_funnels_compute_requires_csrf(client, app):
    # A logged-in cookie principal must present a CSRF token for the POST.
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post(
        "/funnels/compute",
        data={"steps": ["app_open"], "window": "30", "app_id": app.config["DEMO_APP_ID"]},
    )
    assert resp.status_code == 403


# --- /adoption ---------------------------------------------------------------

def test_adoption_index_success(client):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/adoption").status_code == 200


def test_adoption_index_requires_auth(client):
    assert client.get("/adoption").status_code == 401


# --- /adoption/fragment (regression for the undefined app_id bug) ------------

def test_adoption_fragment_empty_state_no_feature(client, app):
    # Regression: the fragment previously referenced an undefined ``app_id`` and
    # raised a 500 on the empty-state path. It must now return 200.
    login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.get(f"/adoption/fragment?app_id={app.config['DEMO_APP_ID']}")
    assert resp.status_code == 200


def test_adoption_fragment_invalid_feature_id(client, app):
    login(client, ANALYST_USER, ANALYST_PASS)
    # A non-numeric feature_id coerces to 0 -> empty-state, not an error.
    resp = client.get(
        f"/adoption/fragment?app_id={app.config['DEMO_APP_ID']}&feature_id=abc"
    )
    assert resp.status_code == 200


def test_adoption_fragment_with_feature(client, app):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    client.post(
        "/adoption/features",
        data={"name": "Onboarding", "events": "signup",
              "app_id": app.config["DEMO_APP_ID"], "csrf_token": csrf},
    )
    # Resolve the created feature id.
    from pulsetrack.db import connection as db_connection
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        fid = conn.execute(
            "SELECT id FROM features WHERE name = 'Onboarding'"
        ).fetchone()["id"]
    finally:
        conn.close()
    resp = client.get(
        f"/adoption/fragment?app_id={app.config['DEMO_APP_ID']}&feature_id={fid}"
    )
    assert resp.status_code == 200


def test_adoption_fragment_requires_auth(client):
    assert client.get("/adoption/fragment").status_code == 401


# --- /cohorts ----------------------------------------------------------------

def test_cohorts_success(client):
    login(client, ADMIN_USER, ADMIN_PASS)
    assert client.get("/cohorts").status_code == 200


def test_cohorts_analyst_allowed(client):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/cohorts").status_code == 200


def test_cohorts_requires_auth(client):
    assert client.get("/cohorts").status_code == 401
