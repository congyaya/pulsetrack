"""Admin routes: app registration, SDK token rotation, retention, sessionizing.

All routes are admin-only (write capability). Analysts and SDK tokens are
rejected by the RBAC decorators.
"""
from __future__ import annotations

import logging

from flask import (Blueprint, current_app, redirect, render_template,
                   request, session, url_for)

from ...auth.decorators import admin_only
from ...db.connection import get_db
from ...errors import ApiError
from ...security.audit import write_audit
from ...services import apps as apps_svc
from ...services import retention as retention_svc
from ...services import sessionizer

logger = logging.getLogger("pulsetrack.admin")
bp = Blueprint("admin", __name__)


@bp.get("/admin")
@admin_only
def index():
    conn = get_db()
    apps = apps_svc.list_apps(conn)
    apps_with_tokens = []
    for a in apps:
        apps_with_tokens.append({
            "app": a,
            "tokens": apps_svc.list_tokens(conn, a["id"]),
        })
    retention_days = retention_svc.get_config(conn, current_app.config["DEFAULT_RETENTION_DAYS"])
    new_token = session.pop("new_token", None)
    return render_template(
        "admin/index.html",
        apps=apps_with_tokens,
        retention_days=retention_days,
        retention_choices=current_app.config["RETENTION_CHOICES"],
        new_token=new_token,
    )


@bp.post("/admin/apps")
@admin_only
def create_app_route():
    conn = get_db()
    name = request.form.get("name", "")
    platform = request.form.get("platform", "")
    app_id = apps_svc.register_app(conn, name, platform)
    token = apps_svc.create_token(conn, app_id)
    write_audit(conn, "app_registered", target=name, detail=f"app_id={app_id}")
    write_audit(conn, "token_created", target=f"app_id={app_id}")
    conn.commit()
    session["new_token"] = {"app": name, "token": token["token"]}
    logger.info("app_registered name=%s id=%s", name, app_id)
    return redirect(url_for("admin.index"))


@bp.post("/admin/apps/<int:app_id>/rotate")
@admin_only
def rotate_token_route(app_id: int):
    conn = get_db()
    app = apps_svc.get_app(conn, app_id)
    token = apps_svc.rotate_token(conn, app_id)
    write_audit(conn, "token_rotated", target=f"app_id={app_id}", detail=app["name"])
    conn.commit()
    session["new_token"] = {"app": app["name"], "token": token["token"]}
    logger.info("token_rotated app_id=%s", app_id)
    return redirect(url_for("admin.index"))


@bp.post("/admin/retention")
@admin_only
def set_retention():
    conn = get_db()
    try:
        days = int(request.form.get("purge_days", 0))
    except (TypeError, ValueError):
        raise ApiError(400, "Invalid retention value")
    retention_svc.set_config(conn, days)
    write_audit(conn, "config_change", target="retention", detail=f"purge_days={days}")
    conn.commit()
    logger.info("retention_set days=%s", days)
    return redirect(url_for("admin.index"))


@bp.post("/admin/retention/purge")
@admin_only
def purge_now():
    conn = get_db()
    deleted = retention_svc.purge_old_events(conn)
    write_audit(conn, "retention_purge", detail=f"deleted={deleted}")
    conn.commit()
    logger.info("retention_purge deleted=%s", deleted)
    return redirect(url_for("admin.index"))


@bp.post("/admin/apps/<int:app_id>/sessionize")
@admin_only
def sessionize(app_id: int):
    """Recompute stitched sessions for an app (used after bulk seeding)."""
    conn = get_db()
    apps_svc.get_app(conn, app_id)
    count = sessionizer.stitch_for_app(conn, app_id)
    write_audit(conn, "sessionize", target=f"app_id={app_id}", detail=f"sessions={count}")
    conn.commit()
    return redirect(url_for("admin.index"))
