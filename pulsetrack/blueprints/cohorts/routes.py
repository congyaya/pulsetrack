"""Retention cohort routes (read-only; admin + analyst)."""
from __future__ import annotations

from flask import Blueprint, current_app, render_template

from ...auth.decorators import analyst_read
from ...db.connection import get_db
from ...services import cohort as cohort_svc
from ..helpers import active_app_id, list_apps_brief

bp = Blueprint("cohorts", __name__)


@bp.get("/cohorts")
@analyst_read
def index():
    conn = get_db()
    app_id = active_app_id(conn)
    days = current_app.config["COHORT_DAYS"]
    grid = cohort_svc.retention_triangle(conn, app_id, days=days) if app_id else None
    return render_template(
        "cohorts/index.html",
        apps=list_apps_brief(conn), app_id=app_id,
        grid=grid, day_headers=list(range(1, days + 1)),
    )
