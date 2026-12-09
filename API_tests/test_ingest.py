"""Ingestion endpoint: accept/reject, dedup, DB state, error contract."""
from conftest import login, ADMIN_USER, ADMIN_PASS

from pulsetrack.db import connection as db_connection


def _hdr(app):
    return {"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"}


def _event(**over):
    base = {"event_name": "open", "ts": 1_700_000_000_000,
            "session_id": "s1", "user_id": "u1"}
    base.update(over)
    return base


def _event_count(app):
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        return conn.execute(
            "SELECT COUNT(*) AS c FROM events WHERE app_id = ?",
            (app.config["DEMO_APP_ID"],),
        ).fetchone()["c"]
    finally:
        conn.close()


def test_valid_batch_increases_row_count(client, app):
    before = _event_count(app)
    resp = client.post("/api/ingest",
                       json={"events": [_event(user_id="a"), _event(user_id="b")]},
                       headers=_hdr(app))
    assert resp.status_code == 200
    assert resp.get_json()["accepted"] == 2
    assert _event_count(app) == before + 2


def test_mixed_batch_returns_207_with_reasons(client, app):
    resp = client.post("/api/ingest",
                       json={"events": [_event(user_id="ok"), {"event_name": "bad"}]},
                       headers=_hdr(app))
    assert resp.status_code == 207
    body = resp.get_json()
    assert body["accepted"] == 1
    assert body["rejected_count"] == 1
    assert body["rejected"][0]["index"] == 1
    assert "reason" in body["rejected"][0]


def test_duplicate_batch_is_deduped(client, app):
    batch = {"events": [_event(user_id="dup", session_id="z", ts=1_700_000_111_000)]}
    first = client.post("/api/ingest", json=batch, headers=_hdr(app))
    before = _event_count(app)
    second = client.post("/api/ingest", json=batch, headers=_hdr(app))
    assert first.get_json()["accepted"] == 1
    assert second.get_json()["accepted"] == 0
    assert second.get_json()["duplicates"] == 1
    assert _event_count(app) == before  # no new rows


def test_malformed_body_error_envelope(client, app):
    resp = client.post("/api/ingest", data="not json", headers=_hdr(app),
                       content_type="application/json")
    assert resp.status_code == 400
    body = resp.get_json()
    assert set(["code", "msg"]).issubset(body.keys())
    assert body["code"] == 400


def test_oversized_batch_rejected(client, app):
    resp = client.post("/api/ingest",
                       json={"events": [_event()] * 2001}, headers=_hdr(app))
    assert resp.status_code == 413
    assert resp.get_json()["code"] == 413
