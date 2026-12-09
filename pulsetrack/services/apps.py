"""Application registration and SDK token lifecycle."""
from __future__ import annotations

import sqlite3
import time
from typing import List, Optional

from ..errors import ApiError
from ..extensions import get_crypto
from ..security.tokens import generate_token
from ..validation.sanitize import require_str


def _now_ms() -> int:
    return int(time.time() * 1000)


def register_app(conn: sqlite3.Connection, name: str, platform: Optional[str]) -> int:
    name = require_str(name, "name", max_len=128)
    platform = (platform or "").strip()[:64] or None
    existing = conn.execute("SELECT id FROM apps WHERE name = ?", (name,)).fetchone()
    if existing:
        raise ApiError(409, f"App '{name}' already exists")
    cur = conn.execute(
        "INSERT INTO apps (name, platform, created_at) VALUES (?, ?, ?)",
        (name, platform, _now_ms()),
    )
    return cur.lastrowid


def list_apps(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute(
        """
        SELECT a.*,
               (SELECT COUNT(*) FROM sdk_tokens t
                WHERE t.app_id = a.id AND t.revoked_at IS NULL) AS active_tokens,
               (SELECT COUNT(*) FROM events e WHERE e.app_id = a.id) AS event_count
        FROM apps a ORDER BY a.created_at DESC
        """
    ).fetchall()


def app_exists(conn: sqlite3.Connection, app_id: int) -> bool:
    """Return True if an app with ``app_id`` exists."""
    return conn.execute(
        "SELECT 1 FROM apps WHERE id = ?", (app_id,)
    ).fetchone() is not None


def first_app_id(conn: sqlite3.Connection) -> Optional[int]:
    """Return the id of the earliest-registered app, or None if none exist."""
    row = conn.execute(
        "SELECT id FROM apps ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    return row["id"] if row else None


def list_apps_brief(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    """Return id + name for every app (used to populate app selectors)."""
    return conn.execute(
        "SELECT id, name FROM apps ORDER BY created_at ASC"
    ).fetchall()


def get_app(conn: sqlite3.Connection, app_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM apps WHERE id = ?", (app_id,)).fetchone()
    if row is None:
        raise ApiError(404, "App not found")
    return row


def create_token(conn: sqlite3.Connection, app_id: int) -> dict:
    """Issue a new SDK token for an app. The full secret is returned once."""
    get_app(conn, app_id)  # validates existence
    prefix, full = generate_token()
    token_hash = get_crypto().token_hash(full)
    cur = conn.execute(
        """
        INSERT INTO sdk_tokens (app_id, prefix, token_hash, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (app_id, prefix, token_hash, _now_ms()),
    )
    return {"token_id": cur.lastrowid, "prefix": prefix, "token": full}


def rotate_token(conn: sqlite3.Connection, app_id: int) -> dict:
    """Revoke all active tokens for the app and issue a fresh one."""
    get_app(conn, app_id)
    conn.execute(
        "UPDATE sdk_tokens SET revoked_at = ? WHERE app_id = ? AND revoked_at IS NULL",
        (_now_ms(), app_id),
    )
    return create_token(conn, app_id)


def list_tokens(conn: sqlite3.Connection, app_id: int) -> List[sqlite3.Row]:
    return conn.execute(
        """
        SELECT id, prefix, created_at, revoked_at
        FROM sdk_tokens WHERE app_id = ? ORDER BY created_at DESC
        """,
        (app_id,),
    ).fetchall()
