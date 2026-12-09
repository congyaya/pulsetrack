"""Authentication endpoints: login, wrong password, lockout, logout."""
from conftest import ADMIN_PASS, ADMIN_USER, login, login_csrf_token


def test_login_success_sets_cookie(client):
    csrf = login_csrf_token(client)
    resp = client.post("/login", data={"username": ADMIN_USER, "password": ADMIN_PASS,
                                       "csrf_token": csrf})
    assert resp.status_code in (302, 303)
    # Session cookie is issued.
    assert any("pt_session" in c for c in resp.headers.getlist("Set-Cookie"))


def test_login_wrong_password_401(client):
    csrf = login_csrf_token(client)
    resp = client.post("/login", data={"username": ADMIN_USER, "password": "nope",
                                       "csrf_token": csrf})
    assert resp.status_code == 401


def test_login_without_csrf_rejected(client):
    # Login-CSRF defense: a POST that does not echo the pre-auth token is refused
    # and no session is established.
    resp = client.post("/login", data={"username": ADMIN_USER, "password": ADMIN_PASS})
    assert resp.status_code == 400
    assert not any("pt_session" in c for c in resp.headers.getlist("Set-Cookie"))


def test_protected_route_requires_login(client):
    resp = client.get("/")
    # Unauthenticated browser request is rejected (401 error page).
    assert resp.status_code == 401


def test_lockout_after_five_failures(client):
    csrf = login_csrf_token(client)
    for _ in range(5):
        client.post("/login", data={"username": ADMIN_USER, "password": "bad",
                                    "csrf_token": csrf})
    # Even the correct password is now refused while locked.
    resp = client.post("/login", data={"username": ADMIN_USER, "password": ADMIN_PASS,
                                       "csrf_token": csrf})
    assert resp.status_code == 401
    body = resp.get_data(as_text=True).lower()
    assert "locked" in body


def test_logout_clears_session(client):
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post("/logout", data={"csrf_token": csrf})
    assert resp.status_code in (302, 303)
    # After logout, the dashboard is no longer accessible.
    assert client.get("/").status_code == 401


def test_logout_anonymous_rejected(client):
    # An anonymous caller (no auth cookie) must not reach the logout handler;
    # login_required rejects with 401 rather than returning a 302 redirect.
    resp = client.post("/logout")
    assert resp.status_code == 401


def test_logout_sdk_bearer_forbidden(client, app):
    # An SDK Bearer principal is authenticated but the wrong kind for a UI
    # route, so logout is forbidden (403), not a 302 redirect.
    resp = client.post(
        "/logout",
        headers={"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"},
    )
    assert resp.status_code == 403
