"""SDK token rotation: old token rejected, new accepted, audit recorded."""
import re

from conftest import ADMIN_PASS, ADMIN_USER, login

from pulsetrack.db import connection as db_connection

TOKEN_RE = re.compile(r"pt_[A-Za-z0-9_\-]{8,}")


def _ingest(client, token):
    return client.post(
        "/api/ingest",
        json={"events": [{"event_name": "open", "ts": 1_700_000_000_000,
                          "session_id": "s1", "user_id": "u1"}]},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_rotation_invalidates_old_and_issues_new(client, app):
    old_token = app.config["DEMO_TOKEN"]
    app_id = app.config["DEMO_APP_ID"]
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)

    # Old token works before rotation.
    assert _ingest(client, old_token).status_code == 200

    # Rotate.
    resp = client.post(f"/admin/apps/{app_id}/rotate",
                       data={"csrf_token": csrf}, follow_redirects=False)
    assert resp.status_code in (302, 303)

    # The new token is revealed once on the admin page.
    page = client.get("/admin").get_data(as_text=True)
    match = TOKEN_RE.search(page)
    assert match, "rotated token should be displayed once"
    new_token = match.group(0)
    assert new_token != old_token

    # Old token now rejected; new token accepted.
    assert _ingest(client, old_token).status_code == 401
    assert _ingest(client, new_token).status_code == 200


def test_rotation_writes_audit_row(client, app):
    app_id = app.config["DEMO_APP_ID"]
    csrf, _ = login(client, ADMIN_USER, ADMIN_PASS)
    client.post(f"/admin/apps/{app_id}/rotate", data={"csrf_token": csrf})

    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE action = 'token_rotated'"
        ).fetchone()
    finally:
        conn.close()
    assert row["c"] >= 1
