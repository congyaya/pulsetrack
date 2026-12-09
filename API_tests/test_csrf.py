"""CSRF protection on state-changing UI forms (SDK Bearer is exempt)."""
from conftest import ADMIN_PASS, ADMIN_USER, login


def test_post_without_csrf_rejected(client):
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post("/admin/apps", data={"name": "NoCSRF", "platform": "iOS"})
    assert resp.status_code == 403


def test_post_with_csrf_succeeds(client, admin_csrf):
    resp = client.post(
        "/admin/apps",
        data={"name": "WithCSRF", "platform": "iOS", "csrf_token": admin_csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)


def test_csrf_via_header_accepted(client, admin_csrf):
    resp = client.post(
        "/admin/apps",
        data={"name": "HeaderCSRF", "platform": "iOS"},
        headers={"X-CSRF-Token": admin_csrf},
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)


def test_wrong_csrf_token_rejected(client):
    login(client, ADMIN_USER, ADMIN_PASS)
    resp = client.post("/admin/apps",
                       data={"name": "Bad", "platform": "iOS", "csrf_token": "deadbeef"})
    assert resp.status_code == 403
