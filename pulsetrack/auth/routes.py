"""Authentication UI routes: login and logout."""
from __future__ import annotations

import logging
import secrets

from flask import (Blueprint, current_app, g, make_response, redirect,
                   render_template, request, session, url_for)

from ..db.connection import get_db
from ..security import csrf as csrf_lib
from ..security.audit import write_audit
from ..validation.sanitize import clean_text
from . import session as session_svc
from .decorators import current_user, login_required

logger = logging.getLogger("pulsetrack.auth")
bp = Blueprint("auth", __name__)

# Context bound into the pre-auth CSRF token. There is no server-side session
# before login, so the per-browser secret is held in Flask's signed cookie.
_LOGIN_CSRF_CONTEXT = "login"


def _issue_login_csrf() -> str:
    """Return a CSRF token for the login form, minting a per-browser secret.

    The secret lives in Flask's signed (HttpOnly, SameSite=Lax) cookie; the
    rendered token is ``HMAC(secret, "login")`` -- the same construction used
    for authenticated forms, so a cross-site forgery cannot present a valid one.
    """
    secret = session.get("login_csrf_secret")
    if not secret:
        secret = secrets.token_hex(32)
        session["login_csrf_secret"] = secret
    return csrf_lib.make_token(secret, _LOGIN_CSRF_CONTEXT)


def _login_csrf_valid() -> bool:
    secret = session.get("login_csrf_secret")
    token = (request.form.get(csrf_lib.CSRF_FIELD)
             or request.headers.get(csrf_lib.CSRF_HEADER) or "")
    return bool(secret) and csrf_lib.verify_token(secret, _LOGIN_CSRF_CONTEXT, token)


@bp.get("/login")
def login_form():
    if current_user():
        return redirect(url_for("dashboard.index"))
    # Pass the pre-auth token as ``csrf_token`` so base.html's meta tag and the
    # form's hidden field both carry it (explicit context wins over the empty
    # value injected by the anonymous context processor).
    return render_template("login.html", error=None, csrf_token=_issue_login_csrf())


@bp.post("/login")
def login_submit():
    conn = get_db()
    cfg = current_app.config

    # Login-CSRF defense: reject a POST that does not echo the pre-auth token.
    if not _login_csrf_valid():
        logger.info("login_rejected reason=csrf")
        return render_template(
            "login.html",
            error="Your session expired. Please try signing in again.",
            csrf_token=_issue_login_csrf(),
        ), 400

    username = clean_text(request.form.get("username"), max_len=128) or ""
    password = request.form.get("password") or ""

    result = session_svc.authenticate(
        conn, username, password,
        max_failures=cfg["MAX_FAILED_LOGINS"],
        lockout_minutes=cfg["LOCKOUT_MINUTES"],
        ip=request.remote_addr,
    )

    if not result["ok"]:
        if result["reason"] == "locked":
            mins = max(1, round(result["locked_ms"] / 60000))
            msg = f"Account locked. Try again in about {mins} minute(s)."
        else:
            msg = "Invalid username or password."
        write_audit(conn, "login_failed", target=username, detail=result["reason"],
                    actor_type="user", actor_id=username)
        conn.commit()
        logger.info("login_failed user=%s reason=%s", username, result["reason"])
        return render_template("login.html", error=msg,
                               csrf_token=_issue_login_csrf()), 401

    user = result["user"]
    web = session_svc.create_web_session(conn, user["id"], cfg["SESSION_TTL_HOURS"])
    write_audit(conn, "login_success", target=username,
                actor_type="user", actor_id=str(user["id"]))
    conn.commit()
    logger.info("login_success user=%s role=%s", username, user["role"])

    resp = make_response(redirect(url_for("dashboard.index")))
    resp.set_cookie(
        cfg["AUTH_COOKIE_NAME"], web["id"],
        httponly=True, samesite="Lax", secure=cfg["SESSION_COOKIE_SECURE"],
        max_age=cfg["SESSION_TTL_HOURS"] * 3600,
    )
    return resp


@bp.post("/logout")
@login_required
def logout():
    conn = get_db()
    user = current_user()
    if user:
        session_svc.destroy_web_session(conn, user["session_id"])
        write_audit(conn, "logout", actor_type="user", actor_id=str(user["user_id"]))
        conn.commit()
    resp = make_response(redirect(url_for("auth.login_form")))
    resp.delete_cookie(current_app.config["AUTH_COOKIE_NAME"])
    return resp
