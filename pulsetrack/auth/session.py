"""Authentication business logic: login, lockout, and web sessions.

This module owns the credential-verification flow and the account-lockout
state machine (5 consecutive failures -> 15-minute lock). It is deliberately
free of HTTP concerns so it can be unit-tested directly against a connection.
"""
from __future__ import annotations

import secrets
import sqlite3
import time
from typing import Optional

from ..security import passwords
from ..security.csrf import make_token


def _now_ms() -> int:
    return int(time.time() * 1000)


# -- Lockout state machine ----------------------------------------------------
def is_locked(conn: sqlite3.Connection, username: str) -> Optional[int]:
    """Return remaining lock milliseconds if locked, else None."""
    row = conn.execute(
        "SELECT locked_until FROM account_locks WHERE username = ?", (username,)
    ).fetchone()
    if row and row["locked_until"] > _now_ms():
        return row["locked_until"] - _now_ms()
    if row:
        conn.execute("DELETE FROM account_locks WHERE username = ?", (username,))
    return None


def _record_attempt(conn, username, success, ip):
    conn.execute(
        "INSERT INTO login_attempts (username, ts, success, ip) VALUES (?, ?, ?, ?)",
        (username, _now_ms(), 1 if success else 0, ip),
    )


def _recent_failures(conn, username, window_ms) -> int:
    since = _now_ms() - window_ms
    row = conn.execute(
        """
        SELECT COUNT(*) AS c FROM login_attempts
        WHERE username = ? AND success = 0 AND ts >= ?
          AND ts > COALESCE((
              SELECT MAX(ts) FROM login_attempts
              WHERE username = ? AND success = 1
          ), 0)
        """,
        (username, since, username),
    ).fetchone()
    return row["c"]


def authenticate(
    conn: sqlite3.Connection,
    username: str,
    password: str,
    *,
    max_failures: int,
    lockout_minutes: int,
    ip: Optional[str] = None,
) -> dict:
    """Verify credentials enforcing lockout.

    Returns a dict: {"ok": bool, "reason": str, "user": row|None, "locked_ms": int}.
    """
    window_ms = lockout_minutes * 60000
    locked_ms = is_locked(conn, username)
    if locked_ms is not None:
        return {"ok": False, "reason": "locked", "user": None, "locked_ms": locked_ms}

    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

    ok = bool(user) and passwords.verify_password(password, user["password_hash"])
    _record_attempt(conn, username, ok, ip)

    if ok:
        return {"ok": True, "reason": "ok", "user": user, "locked_ms": 0}

    failures = _recent_failures(conn, username, window_ms)
    if failures >= max_failures:
        locked_until = _now_ms() + window_ms
        conn.execute(
            """
            INSERT INTO account_locks (username, locked_until) VALUES (?, ?)
            ON CONFLICT(username) DO UPDATE SET locked_until = excluded.locked_until
            """,
            (username, locked_until),
        )
        return {"ok": False, "reason": "locked", "user": None, "locked_ms": window_ms}

    return {"ok": False, "reason": "bad_credentials", "user": None, "locked_ms": 0}


# -- Web session management ---------------------------------------------------
def create_web_session(conn: sqlite3.Connection, user_id: int, ttl_hours: int) -> dict:
    session_id = secrets.token_hex(32)
    csrf_secret = secrets.token_hex(32)
    now = _now_ms()
    expires = now + ttl_hours * 3600000
    conn.execute(
        """
        INSERT INTO web_sessions (id, user_id, csrf_secret, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (session_id, user_id, csrf_secret, now, expires),
    )
    return {
        "id": session_id,
        "csrf_secret": csrf_secret,
        "csrf_token": make_token(csrf_secret, session_id),
        "expires_at": expires,
    }


def load_web_session(conn: sqlite3.Connection, session_id: str) -> Optional[sqlite3.Row]:
    if not session_id:
        return None
    row = conn.execute(
        """
        SELECT ws.*, u.username, u.role, u.view_tier
        FROM web_sessions ws JOIN users u ON u.id = ws.user_id
        WHERE ws.id = ?
        """,
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] <= _now_ms():
        conn.execute("DELETE FROM web_sessions WHERE id = ?", (session_id,))
        return None
    return row


def destroy_web_session(conn: sqlite3.Connection, session_id: str) -> None:
    conn.execute("DELETE FROM web_sessions WHERE id = ?", (session_id,))
