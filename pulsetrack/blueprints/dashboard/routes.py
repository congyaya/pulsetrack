"""Dashboard routes (read-only; admin + analyst).

Full-page view plus an HTMX fragment endpoint that re-renders the metric cards
and charts when the 7/14/30-day window changes.
"""
from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from ...auth.decorators import analyst_read
from ...db.connection import get_db
from ...services import analytics
from ...validation.sanitize import parse_int
from ..helpers import active_app_id, list_apps_brief

bp = Blueprint("dashboard", __name__)


def _window() -> int:
    windows = current_app.config["DASHBOARD_WINDOWS"]
    w = parse_int(request.values.get("window"), windows[0])
    return w if w in windows else windows[0]


@bp.get("/")
@analyst_read
def index():
    conn = get_db()
    app_id = active_app_id(conn)
    window = _window()
    summary = None
    if app_id is not None:
        summary = analytics.dashboard_summary(
            conn, app_id, window, top_limit=current_app.config["TOP_EVENTS_LIMIT"]
        )
    return render_template(
        "dashboard/index.html",
        apps=list_apps_brief(conn),
        app_id=app_id,
        window=window,
        windows=current_app.config["DASHBOARD_WINDOWS"],
        summary=summary,
    )


@bp.get("/dashboard/fragment")
@analyst_read
def fragment():
    """HTMX partial: metric cards + charts for the selected window."""
    conn = get_db()
    app_id = active_app_id(conn)
    window = _window()
    summary = None
    if app_id is not None:
        summary = analytics.dashboard_summary(
            conn, app_id, window, top_limit=current_app.config["TOP_EVENTS_LIMIT"]
        )
    return render_template(
        "dashboard/_metrics.html",
        app_id=app_id, window=window,
        windows=current_app.config["DASHBOARD_WINDOWS"],
        summary=summary,
    )
