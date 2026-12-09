"""Session replay routes (read-only; admin + analyst)."""
from __future__ import annotations

from flask import Blueprint, render_template, request

from ...auth.decorators import analyst_read
from ...db.connection import get_db
from ...services import replay as replay_svc
from ...validation.sanitize import clean_text
from ..helpers import active_app_id, list_apps_brief, viewer_tier

bp = Blueprint("replay", __name__)


@bp.get("/replay")
@analyst_read
def index():
    conn = get_db()
    app_id = active_app_id(conn)
    sessions = replay_svc.list_sessions(conn, app_id) if app_id else []
    return render_template(
        "replay/index.html",
        apps=list_apps_brief(conn), app_id=app_id, sessions=sessions,
    )


@bp.get("/replay/session")
@analyst_read
def session_view():
    conn = get_db()
    app_id = active_app_id(conn)
    session_key = clean_text(request.args.get("session_key"), max_len=64) or ""
    stream = replay_svc.session_stream(conn, app_id, session_key, viewer_tier())
    return render_template("replay/_timeline.html", stream=stream, app_id=app_id)
