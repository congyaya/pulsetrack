"""CSV export: content, formula-injection neutralization, row cap, audit."""
import os
import time

from conftest import ANALYST_PASS, ANALYST_USER, login

from pulsetrack.db import connection as db_connection
from pulsetrack.services import exporter


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ingest(client, app, event_name):
    # Use a recent timestamp so the event falls inside the export window.
    return client.post(
        "/api/ingest",
        json={"events": [{"event_name": event_name, "ts": _now_ms() - 60_000,
                          "session_id": "s1", "user_id": "u1"}]},
        headers={"Authorization": f"Bearer {app.config['DEMO_TOKEN']}"},
    )


def test_export_returns_csv(client, app):
    _ingest(client, app, "open")
    login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.get(f"/exports/top_events.csv?app_id={app.config['DEMO_APP_ID']}")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["Content-Type"]
    body = resp.get_data(as_text=True)
    assert "event_name,count" in body
    assert "open" in body


def test_export_neutralizes_formula_injection(client, app):
    _ingest(client, app, "=DANGER()")
    login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.get(f"/exports/top_events.csv?app_id={app.config['DEMO_APP_ID']}")
    body = resp.get_data(as_text=True)
    # The dangerous cell is prefixed with a single quote.
    assert "'=DANGER()" in body
    assert "\n=DANGER()" not in body  # never starts a cell with '='


def test_export_writes_audit_row(client, app):
    _ingest(client, app, "open")
    login(client, ANALYST_USER, ANALYST_PASS)
    client.get(f"/exports/top_events.csv?app_id={app.config['DEMO_APP_ID']}")
    conn = db_connection.connect(app.config["DB_PATH"])
    try:
        c = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE action = 'data_export'"
        ).fetchone()["c"]
    finally:
        conn.close()
    assert c >= 1


def test_export_writes_file_under_export_dir(client, app):
    _ingest(client, app, "open")
    login(client, ANALYST_USER, ANALYST_PASS)
    export_dir = app.config["EXPORT_DIR"]
    before = set(os.listdir(export_dir)) if os.path.isdir(export_dir) else set()
    resp = client.get(f"/exports/top_events.csv?app_id={app.config['DEMO_APP_ID']}")
    # Consume the streamed body so the tee generator finishes writing the file.
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200

    assert os.path.isdir(export_dir)
    created = sorted(set(os.listdir(export_dir)) - before)
    assert len(created) == 1, f"expected one new export file, got {created}"
    written = created[0]
    assert written.startswith("pulsetrack_top_events_")
    assert written.endswith(".csv")
    # The persisted file content matches the streamed response exactly
    # (newline="" preserves the CSV CRLF terminators written to disk).
    with open(os.path.join(export_dir, written), encoding="utf-8", newline="") as fh:
        assert fh.read() == body


def test_export_row_cap_enforced():
    # The streaming exporter never emits more than max_rows data rows.
    rows = [[i, i] for i in range(10)]
    out = exporter.to_string(["a", "b"], rows, max_rows=3)
    data_lines = [ln for ln in out.splitlines() if ln]
    # 1 header + 3 data rows.
    assert len(data_lines) == 4


def test_unknown_report_404(client):
    login(client, ANALYST_USER, ANALYST_PASS)
    resp = client.get("/exports/nonsense.csv")
    assert resp.status_code == 404
