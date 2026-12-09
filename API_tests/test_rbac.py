"""RBAC matrix: admin vs analyst vs SDK token across read/write/ingest."""
from conftest import (ADMIN_PASS, ADMIN_USER, ANALYST_PASS, ANALYST_USER,
                      login)


def _auth_header(app):
    return {"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"}


def test_admin_can_read_dashboard(client):
    login(client, ADMIN_USER, ADMIN_PASS)
    assert client.get("/").status_code == 200


def test_analyst_can_read_dashboard(client):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/").status_code == 200


def test_analyst_cannot_access_admin(client):
    login(client, ANALYST_USER, ANALYST_PASS)
    assert client.get("/admin").status_code == 403


def test_analyst_cannot_write_admin_route(client, analyst_csrf):
    resp = client.post(
        "/admin/apps",
        data={"name": "Nope", "platform": "iOS", "csrf_token": analyst_csrf},
    )
    assert resp.status_code == 403


def test_admin_can_access_admin(client):
    login(client, ADMIN_USER, ADMIN_PASS)
    assert client.get("/admin").status_code == 200


def test_sdk_token_cannot_read_dashboard(client, app):
    # An SDK Bearer token is authenticated but is the wrong principal kind for a
    # UI read route -> 403 Forbidden (not 401), matching the RBAC matrix.
    resp = client.get("/", headers=_auth_header(app))
    assert resp.status_code == 403


def test_cookie_user_cannot_ingest(client):
    # A logged-in UI user (no Bearer token) cannot hit the ingest endpoint.
    # It is rejected before reaching the handler: CSRF (403) for the cookie
    # principal, or token-required (401). Either way ingest is denied.
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post("/api/ingest", json={"events": []})
    assert resp.status_code in (401, 403)


def test_sdk_token_can_ingest(client, app):
    resp = client.post(
        "/api/ingest",
        json={"events": [{
            "event_name": "open", "ts": 1_700_000_000_000,
            "session_id": "s1", "user_id": "u1",
        }]},
        headers=_auth_header(app),
    )
    assert resp.status_code == 200
