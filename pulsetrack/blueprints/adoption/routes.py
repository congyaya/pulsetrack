"""Feature adoption routes.

Analysts view adoption over time; defining a feature (a named set of events) is
a write action restricted to admins.
"""
from __future__ import annotations

from flask import Blueprint, redirect, render_template, request, url_for

from ...auth.decorators import admin_only, analyst_read
from ...db.connection import get_db
from ...errors import ApiError
from ...security.audit import write_audit
from ...services import adoption as adoption_svc
from ...services import features as features_svc
from ...validation.sanitize import parse_int
from ..helpers import active_app_id, list_apps_brief

bp = Blueprint("adoption", __name__)


@bp.get("/adoption")
@analyst_read
def index():
    conn = get_db()
    app_id = active_app_id(conn)
    features = features_svc.list_features(conn, app_id) if app_id else []
    return render_template(
        "adoption/index.html",
        apps=list_apps_brief(conn), app_id=app_id, features=features,
    )


@bp.get("/adoption/fragment")
@analyst_read
def fragment():
    conn = get_db()
    app_id = active_app_id(conn)
    feature_id = parse_int(request.args.get("feature_id"), 0)
    window = parse_int(request.args.get("window"), 30, lo=1, hi=365)
    if not feature_id:
        return render_template("adoption/_chart.html", data=None,
                               app_id=app_id, window=window, feature_id=feature_id)
    data = adoption_svc.feature_adoption(conn, feature_id, window_days=window, expected_app_id=app_id)
    return render_template("adoption/_chart.html", data=data,
                           app_id=app_id, window=window, feature_id=feature_id)


@bp.post("/adoption/features")
@admin_only
def create_feature():
    conn = get_db()
    app_id = active_app_id(conn)
    if app_id is None:
        raise ApiError(404, "No application registered")
    name = request.form.get("name", "")
    events = [e.strip() for e in request.form.get("events", "").split(",") if e.strip()]
    fid = features_svc.create_feature(conn, app_id, name, events)
    write_audit(conn, "feature_created", target=name, detail=f"events={events}")
    conn.commit()
    return redirect(url_for("adoption.index", app_id=app_id))
