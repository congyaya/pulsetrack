"""Cross-app isolation at the HTTP boundary: exports, dashboard, and replay
scoped to one app never expose another app's data."""
import time

from conftest import ADMIN_PASS, ADMIN_USER, ANALYST_PASS, ANALYST_USER, login

from pulsetrack.db import connection as db_connection
from pulsetrack.services import apps as apps_svc
from pulsetrack.services import features as features_svc


def _now_ms() -> int:
    return int(time.time() * 1000)


def _make_second_app(app):
    """Register a second app with its own SDK token. Returns (app_id, token)."""
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        app_b = apps_svc.register_app(conn, "Isolation App B", "Android")
        token_b = apps_svc.create_token(conn, app_b)["token"]
        conn.commit()
    finally:
        conn.close()
    return app_b, token_b


def _ingest(client, token, event_name, user_id):
    return client.post(
        "/api/ingest",
        json={"events": [{"event_name": event_name, "ts": _now_ms() - 60_000,
                          "session_id": "s1", "user_id": user_id}]},
        headers={"Authorization": f"Bearer {token}"},
    )


def _setup(client, app):
    app_a = app.config["DEMO_APP_ID"]
    token_a = app.config["DEMO_TOKEN"]
    app_b, token_b = _make_second_app(app)
    _ingest(client, token_a, "alpha_evt", "alpha-user")
    _ingest(client, token_b, "beta_evt", "beta-user")
    return app_a, app_b


def test_export_does_not_bleed(client, app):
    app_a, app_b = _setup(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)

    body_a = client.get(f"/exports/top_events.csv?app_id={app_a}").get_data(as_text=True)
    assert "alpha_evt" in body_a
    assert "beta_evt" not in body_a

    body_b = client.get(f"/exports/top_events.csv?app_id={app_b}").get_data(as_text=True)
    assert "beta_evt" in body_b
    assert "alpha_evt" not in body_b


def test_dashboard_does_not_bleed(client, app):
    app_a, app_b = _setup(client, app)
    login(client, ANALYST_USER, ANALYST_PASS)

    page_a = client.get(f"/?app_id={app_a}").get_data(as_text=True)
    assert "alpha_evt" in page_a
    assert "beta_evt" not in page_a


def test_replay_session_key_not_cross_app(client, app):
    app_a, app_b = _setup(client, app)
    # Resolve App B's stitched session key.
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        key_b = conn.execute(
            "SELECT session_key FROM sessions WHERE app_id = ?", (app_b,)
        ).fetchone()["session_key"]
    finally:
        conn.close()

    login(client, ADMIN_USER, ADMIN_PASS)
    # Requesting App B's session under App A must not resolve.
    resp = client.get(f"/replay/session?app_id={app_a}&session_key={key_b}")
    assert resp.status_code == 404


def _make_feature(app, app_id, name, events):
    """Define a feature under ``app_id``. Returns its feature id."""
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        fid = features_svc.create_feature(conn, app_id, name, events)
        conn.commit()
    finally:
        conn.close()
    return fid


def test_adoption_feature_id_cannot_cross_app(client, app):
    # Regression: a feature_id belonging to App B must not bypass the selected
    # app_id=A on either the HTMX fragment or the CSV export. Previously the
    # services silently adopted the feature's own app_id and leaked B's data.
    app_a, app_b = _setup(client, app)
    feature_b = _make_feature(app, app_b, "Beta Feature", ["beta_evt"])
    login(client, ANALYST_USER, ANALYST_PASS)

    frag = client.get(f"/adoption/fragment?feature_id={feature_b}&app_id={app_a}")
    assert frag.status_code == 404
    assert "beta_evt" not in frag.get_data(as_text=True)

    exp = client.get(f"/exports/adoption.csv?feature_id={feature_b}&app_id={app_a}")
    assert exp.status_code == 404
    assert "beta_evt" not in exp.get_data(as_text=True)


def test_adoption_feature_id_works_under_own_app(client, app):
    # Positive case: the same feature with its OWN app selected still resolves.
    app_a, app_b = _setup(client, app)
    feature_b = _make_feature(app, app_b, "Beta Feature", ["beta_evt"])
    login(client, ANALYST_USER, ANALYST_PASS)

    frag = client.get(f"/adoption/fragment?feature_id={feature_b}&app_id={app_b}")
    assert frag.status_code == 200

    exp = client.get(f"/exports/adoption.csv?feature_id={feature_b}&app_id={app_b}")
    assert exp.status_code == 200
    assert "text/csv" in exp.headers["Content-Type"]


def test_htmx_fragment_error_returns_fragment_not_full_page(client, app):
    # Regression: when an HTMX fragment request errors, the handler must return a
    # small inline error fragment (so HTMX swaps it in place), not the full-page
    # error template with nav/page chrome. Drives the cross-app adoption 404.
    app_a, app_b = _setup(client, app)
    feature_b = _make_feature(app, app_b, "Beta Feature", ["beta_evt"])
    login(client, ANALYST_USER, ANALYST_PASS)

    resp = client.get(
        f"/adoption/fragment?feature_id={feature_b}&app_id={app_a}",
        headers={"HX-Request": "true"},
    )
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    # It is a fragment: no full-page markers.
    assert "<html" not in body.lower()
    assert "<nav" not in body.lower()
    assert "<!doctype" not in body.lower()
    # It still carries the error info.
    assert "Feature not found" in body
    assert "Correlation ID" in body


def test_non_htmx_fragment_error_returns_full_page(client, app):
    # The non-HTMX path is unchanged: the same error rendered for a normal
    # browser request still returns the full-page error template (page chrome).
    app_a, app_b = _setup(client, app)
    feature_b = _make_feature(app, app_b, "Beta Feature", ["beta_evt"])
    login(client, ANALYST_USER, ANALYST_PASS)

    resp = client.get(f"/adoption/fragment?feature_id={feature_b}&app_id={app_a}")
    assert resp.status_code == 404
    body = resp.get_data(as_text=True)
    # Full page: base layout markers present.
    assert "<html" in body.lower()
    assert "<nav" in body.lower()
    assert "Correlation ID" in body
