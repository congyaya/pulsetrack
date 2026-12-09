"""CSV export routes (read-only; admin + analyst).

Any visible report can be exported. Output is streamed and capped at 50,000
rows per file; every cell is neutralized against spreadsheet formula injection.
Each export is recorded in the audit log with the request correlation id.
"""
from __future__ import annotations

import json
import os

from flask import Blueprint, Response, current_app, request

from ...auth.decorators import analyst_read
from ...db.connection import get_db
from ...errors import ApiError
from ...security.audit import write_audit
from ...services import (adoption, analytics, cohort, exporter, funnel,
                         replay)
from ...validation.sanitize import parse_int
from ..helpers import active_app_id, viewer_tier

bp = Blueprint("exports", __name__)


def _top_events_report(conn, app_id, window):
    start_ms, end_ms = analytics.window_range(window)
    rows = analytics.top_events(conn, app_id, start_ms, end_ms,
                                limit=current_app.config["EXPORT_MAX_ROWS"])
    header = ["event_name", "count"]
    data = ([r["event_name"], r["count"]] for r in rows)
    return header, data


def _dau_report(conn, app_id, window):
    start_ms, end_ms = analytics.window_range(window)
    rows = analytics.dau(conn, app_id, start_ms, end_ms)
    return ["day", "dau"], ([r["day"], r["dau"]] for r in rows)


def _sessions_report(conn, app_id, window):
    start_ms, end_ms = analytics.window_range(window)
    rows = analytics.sessions_per_day(conn, app_id, start_ms, end_ms)
    return ["day", "sessions"], ([r["day"], r["sessions"]] for r in rows)


def _cohort_report(conn, app_id, window):
    grid = cohort.retention_triangle(conn, app_id, days=current_app.config["COHORT_DAYS"])
    header = ["cohort", "size"] + [f"day_{d}" for d in range(1, grid["days"] + 1)]
    def gen():
        for c in grid["cohorts"]:
            yield [c["label"], c["size"]] + [
                "" if v is None else v for v in c["cells"]
            ]
    return header, gen()


def _dashboard_report(conn, app_id, window):
    """Scalar dashboard metrics for the window as metric/value pairs."""
    summary = analytics.dashboard_summary(
        conn, app_id, window, top_limit=current_app.config["TOP_EVENTS_LIMIT"]
    )
    header = ["metric", "value"]
    rows = [
        ["window_days", summary["window_days"]],
        ["active_users", summary["active_users"]],
        ["total_sessions", summary["total_sessions"]],
        ["peak_dau", summary["peak_dau"]],
        ["avg_session_duration_ms", round(summary["avg_session_duration_ms"], 2)],
        ["avg_session_duration_label", summary["avg_session_duration_label"]],
    ]
    return header, iter(rows)


def _funnel_report(conn, app_id, window):
    """Conversion per step for the funnel described by the ``steps`` args."""
    steps = [s.strip() for s in request.args.getlist("steps") if s and s.strip()]
    header = ["order", "event_name", "users_reached", "conversion_pct", "dropoff_pct"]
    if not steps:
        return header, iter(())
    result = funnel.funnel_conversion(conn, app_id, steps, window_days=window)
    data = ([s["order"], s["event_name"], s["users_reached"],
             s["conversion_pct"], s["dropoff_pct"]] for s in result["steps"])
    return header, data


def _adoption_report(conn, app_id, window):
    """Weekly adoption series for a single feature (``feature_id`` arg)."""
    feature_id = parse_int(request.args.get("feature_id"), 0)
    if not feature_id:
        raise ApiError(400, "feature_id is required")
    data = adoption.feature_adoption(conn, feature_id, window_days=window, expected_app_id=app_id)
    header = ["week", "adopters", "active_users", "adoption_pct"]
    rows = ([s["week"], s["adopters"], s["active_users"], s["adoption_pct"]]
            for s in data["series"])
    return header, rows


def _replay_report(conn, app_id, window):
    """Masked, chronological event stream for one session (``session_key`` arg).

    Masking honors the viewer's tier exactly as the on-screen replay does, so an
    analyst export never reveals more than the analyst can see in the UI.
    """
    session_key = (request.args.get("session_key") or "").strip()[:64]
    if not session_key:
        raise ApiError(400, "session_key is required")
    stream = replay.session_stream(conn, app_id, session_key, viewer_tier())
    header = ["time", "event_name", "screen_name", "platform", "device_model",
              "os_version", "app_version", "properties"]
    def gen():
        for e in stream["events"]:
            yield [e["time_label"], e["event_name"], e["screen_name"],
                   e["platform"], e["device_model"], e["os_version"],
                   e["app_version"], json.dumps(e["properties"], sort_keys=True)]
    return header, gen()


_REPORTS = {
    "top_events": _top_events_report,
    "dau": _dau_report,
    "sessions": _sessions_report,
    "cohorts": _cohort_report,
    "dashboard": _dashboard_report,
    "funnel": _funnel_report,
    "adoption": _adoption_report,
    "replay": _replay_report,
}


@bp.get("/exports/<report>.csv")
@analyst_read
def export_csv(report: str):
    if report not in _REPORTS:
        raise ApiError(404, f"Unknown report '{report}'")
    conn = get_db()
    app_id = active_app_id(conn)
    if app_id is None:
        raise ApiError(404, "No application registered")
    window = parse_int(request.args.get("window"), 30, lo=1, hi=365)

    header, rows = _REPORTS[report](conn, app_id, window)
    max_rows = current_app.config["EXPORT_MAX_ROWS"]

    # Persist each export under EXPORT_DIR with a traversal-safe, timestamped
    # name while streaming the identical bytes back to the client.
    export_path = exporter.build_export_path(current_app.config["EXPORT_DIR"], report)
    filename = os.path.basename(export_path)

    write_audit(conn, "data_export", target=report,
                detail=f"app_id={app_id} window={window} max_rows={max_rows} file={filename}")
    conn.commit()

    return Response(
        exporter.stream_csv_to_file(export_path, header, rows, max_rows=max_rows),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
