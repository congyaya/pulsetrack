"""Shared helpers for UI blueprints (app selection, viewer context)."""
from __future__ import annotations

import sqlite3
from typing import Optional

from flask import request

from ..auth.decorators import current_user
from ..errors import ApiError
from ..services import apps as apps_svc


def active_app_id(conn: sqlite3.Connection) -> Optional[int]:
    """Resolve the app the UI is currently scoped to.

    Priority: explicit ``app_id`` query/form arg -> first registered app.
    Returns None when no apps exist yet. All SQL is delegated to the apps
    service so the blueprint layer holds no database access.
    """
    raw = request.values.get("app_id")
    if raw:
        try:
            app_id = int(raw)
        except (TypeError, ValueError):
            raise ApiError(400, "Invalid app_id")
        if not apps_svc.app_exists(conn, app_id):
            raise ApiError(404, "App not found")
        return app_id
    return apps_svc.first_app_id(conn)


def list_apps_brief(conn: sqlite3.Connection):
    return apps_svc.list_apps_brief(conn)


def viewer_tier() -> int:
    user = current_user()
    return user["view_tier"] if user else 1
