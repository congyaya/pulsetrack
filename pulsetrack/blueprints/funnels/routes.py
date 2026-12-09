"""Funnel builder routes (read-only analysis; admin + analyst).

The funnel is computed on demand from the posted ordered step list, so adding,
removing, or reordering steps re-renders the funnel fragment via HTMX without a
full page reload. Up to 10 steps are supported.
"""
from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from ...auth.decorators import analyst_read
from ...db.connection import get_db
from ...errors import ApiError
from ...services import analytics as analytics_svc
from ...services import funnel as funnel_svc
from ...validation.sanitize import parse_int
from ..helpers import active_app_id, list_apps_brief

bp = Blueprint("funnels", __name__)


@bp.get("/funnels")
@analyst_read
def index():
    conn = get_db()
    app_id = active_app_id(conn)
    events = analytics_svc.distinct_event_names(conn, app_id) if app_id else []
    return render_template(
        "funnels/index.html",
        apps=list_apps_brief(conn), app_id=app_id,
        available_events=events, max_steps=current_app.config["MAX_FUNNEL_STEPS"],
    )


@bp.post("/funnels/compute")
@analyst_read
def compute():
    """HTMX fragment: compute conversion for the posted ordered steps."""
    conn = get_db()
    app_id = active_app_id(conn)
    if app_id is None:
        raise ApiError(404, "No application registered")

    steps = [s.strip() for s in request.form.getlist("steps") if s and s.strip()]
    window = parse_int(request.form.get("window"), 30, lo=1, hi=365)
    if not steps:
        return render_template("funnels/_result.html", result=None, window=window,
                               app_id=app_id, steps=steps)

    result = funnel_svc.funnel_conversion(conn, app_id, steps, window_days=window)
    return render_template("funnels/_result.html", result=result, window=window,
                           app_id=app_id, steps=steps)
