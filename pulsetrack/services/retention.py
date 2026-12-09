"""Data retention configuration and purge job."""
from __future__ import annotations

import logging
import sqlite3
import time

from ..errors import ApiError
from . import sessionizer

logger = logging.getLogger("pulsetrack.retention")

VALID_DAYS = (30, 60, 90, 180)
MS_PER_DAY = 86400000


def _now_ms() -> int:
    return int(time.time() * 1000)


def get_config(conn: sqlite3.Connection, default_days: int = 90) -> int:
    row = conn.execute("SELECT purge_days FROM retention_config WHERE id = 1").fetchone()
    if row is None:
        set_config(conn, default_days)
        return default_days
    return row["purge_days"]


def set_config(conn: sqlite3.Connection, purge_days: int) -> int:
    if purge_days not in VALID_DAYS:
        raise ApiError(400, f"Retention must be one of {VALID_DAYS}")
    conn.execute(
        """
        INSERT INTO retention_config (id, purge_days, updated_at) VALUES (1, ?, ?)
        ON CONFLICT(id) DO UPDATE SET purge_days = excluded.purge_days,
                                      updated_at = excluded.updated_at
        """,
        (purge_days, _now_ms()),
    )
    return purge_days


def purge_old_events(conn: sqlite3.Connection, now_ms: int | None = None) -> int:
    """Delete raw events older than the configured retention window.

    After deleting raw events, the session-derived data (the ``sessions`` table)
    is rebuilt per app so replay and session analytics never serve rows that
    reference purged events. The caller is responsible for committing.
    """
    days = get_config(conn)
    now = now_ms if now_ms is not None else _now_ms()
    cutoff = now - days * MS_PER_DAY
    cur = conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
    deleted = cur.rowcount

    # Rebuild stitched sessions over the retained events so derived analytics
    # stay consistent (orphaned/stale session rows are otherwise left behind).
    if deleted:
        app_ids = [r["id"] for r in conn.execute("SELECT id FROM apps").fetchall()]
        for app_id in app_ids:
            sessionizer.stitch_for_app(conn, app_id)
        logger.info("retention_purge deleted=%s rebuilt_apps=%s", deleted, len(app_ids))
    return deleted
