"""Coverage for shipped GET endpoints that previously had no API tests.

Closes the route-coverage gap flagged by the test-effectiveness gate:
``/healthz`` (readiness probe), ``/funnels`` (funnel builder index), and
``/replay`` (session replay index). Each page route is exercised for admin and
analyst (both allowed by ``analyst_read``) and rejected when unauthenticated.
The funnel index is additionally hit with and without an ``app_id`` query param.
"""
from conftest import (ADMIN_PASS, ADMIN_USER, ANALYST_PASS, ANALYST_USER,
                      login)


# --- GET /healthz ------------------------------------------------------------

def test_healthz_ok(client):
    # The readiness probe is unauthenticated and reports a simple JSON status.
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


# --- GET /funnels ------------------------------------------------------------

def test_funnels_index_admin(client, app):
    login(client, ADMIN_USER, ADMIN_PASS)
    assert client.get("/funnels").status_code == 200


def test_funnels_index_analyst(client, app):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/funnels").status_code == 200


def test_funnels_index_with_app_id(client, app):
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.get(f"/funnels?app_id={app.config['DEMO_APP_ID']}")
    assert resp.status_code == 200


def test_funnels_index_without_app_id(client, app):
    # No explicit app scope still renders the builder (defaults to active app).
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/funnels").status_code == 200


def test_funnels_index_requires_auth(client):
    # An SDK Bearer token would be 403; an anonymous request is 401.
    assert client.get("/funnels").status_code == 401


# --- GET /replay -------------------------------------------------------------

def test_replay_index_admin(client, app):
    login(client, ADMIN_USER, ADMIN_PASS)
    assert client.get("/replay").status_code == 200


def test_replay_index_analyst(client, app):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/replay").status_code == 200


def test_replay_index_with_app_id(client, app):
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.get(f"/replay?app_id={app.config['DEMO_APP_ID']}")
    assert resp.status_code == 200


def test_replay_index_requires_auth(client):
    assert client.get("/replay").status_code == 401
