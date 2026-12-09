"""Principal resolution and RBAC decorators.

Two principal kinds:
  * ``user`` - authenticated via a server-side web session cookie.
  * ``sdk``  - authenticated via an ``Authorization: Bearer`` API token.

The RBAC matrix is enforced by decorators applied to routes:
  * dashboards/funnels/adoption/cohorts/replay/exports -> login + analyst_read
  * admin (apps/tokens/retention/users)                 -> admin_only
  * ingest                                               -> api_token_required
"""
from __future__ import annotations

import functools
from typing import Optional

from flask import current_app, g, request

from ..db.connection import get_db
from ..errors import ApiError
from ..extensions import get_crypto
from ..security.tokens import parse_bearer
from . import session as session_svc


def resolve_principal() -> Optional[dict]:
    """Inspect the request and populate ``g.principal`` (cookie or bearer)."""
    conn = get_db()

    # 1) Bearer SDK token takes precedence when present.
    bearer = parse_bearer(request.headers.get("Authorization"))
    if bearer:
        token_hash = get_crypto().token_hash(bearer)
        row = conn.execute(
            "SELECT id, app_id, revoked_at FROM sdk_tokens WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if row and row["revoked_at"] is None:
            g.principal = {
                "kind": "sdk",
                "token_id": row["id"],
                "app_id": row["app_id"],
            }
            return g.principal
        g.principal = None
        return None

    # 2) Web session cookie.
    cookie_name = current_app.config["AUTH_COOKIE_NAME"]
    sid = request.cookies.get(cookie_name)
    ws = session_svc.load_web_session(conn, sid) if sid else None
    if ws:
        g.principal = {
            "kind": "user",
            "user_id": ws["user_id"],
            "username": ws["username"],
            "role": ws["role"],
            "view_tier": ws["view_tier"],
            "session_id": ws["id"],
            "csrf_secret": ws["csrf_secret"],
        }
        return g.principal

    g.principal = None
    return None


def current_user() -> Optional[dict]:
    p = getattr(g, "principal", None)
    return p if p and p.get("kind") == "user" else None


def _require_user_principal() -> None:
    """Raise 401 if the request carries no principal, 403 if it is the wrong kind.

    A valid-but-wrong principal (e.g. an SDK Bearer token on a UI read route) is
    authenticated, so the correct response is 403 Forbidden, not 401.
    """
    if current_user() is not None:
        return
    if getattr(g, "principal", None) is not None:
        raise ApiError(403, "This credential cannot access this resource")
    raise ApiError(401, "Authentication required")


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        _require_user_principal()
        return fn(*args, **kwargs)
    return wrapper


def role_required(*roles):
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            _require_user_principal()
            if current_user()["role"] not in roles:
                raise ApiError(403, "Insufficient permissions")
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def api_token_required(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        p = getattr(g, "principal", None)
        if not p or p.get("kind") != "sdk":
            raise ApiError(401, "Valid SDK API token required")
        return fn(*args, **kwargs)
    return wrapper


# Convenience aliases mirroring the RBAC matrix.
def admin_only(fn):
    return role_required("admin")(fn)


def analyst_read(fn):
    return role_required("admin", "analyst")(fn)
