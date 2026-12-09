"""Token/IP rate limiting with temporary blacklisting.

Each principal (``token:<id>`` or ``ip:<addr>``) gets a per-minute counter.
Exceeding the configured threshold inserts a blacklist row that blocks the
principal for a cooldown window. State lives in SQLite so it is consistent
across the single process and survives restarts.
"""
from __future__ import annotations

import sqlite3
import time


def _now_ms() -> int:
    return int(time.time() * 1000)


def is_blacklisted(conn: sqlite3.Connection, principal: str) -> bool:
    row = conn.execute(
        "SELECT blocked_until FROM blacklist WHERE principal = ?", (principal,)
    ).fetchone()
    if row is None:
        return False
    if row["blocked_until"] <= _now_ms():
        conn.execute("DELETE FROM blacklist WHERE principal = ?", (principal,))
        return False
    return True


def check_and_increment(
    conn: sqlite3.Connection,
    principal: str,
    limit_per_minute: int,
    blacklist_minutes: int,
) -> bool:
    """Increment the minute counter. Return True if allowed, False if blocked.

    On threshold breach the principal is blacklisted for ``blacklist_minutes``.
    """
    if is_blacklisted(conn, principal):
        return False

    minute_bucket = _now_ms() // 60000
    conn.execute(
        """
        INSERT INTO rate_counters (principal, minute_bucket, count)
        VALUES (?, ?, 1)
        ON CONFLICT(principal, minute_bucket)
        DO UPDATE SET count = count + 1
        """,
        (principal, minute_bucket),
    )
    row = conn.execute(
        "SELECT count FROM rate_counters WHERE principal = ? AND minute_bucket = ?",
        (principal, minute_bucket),
    ).fetchone()

    if row["count"] > limit_per_minute:
        blocked_until = _now_ms() + blacklist_minutes * 60000
        conn.execute(
            """
            INSERT INTO blacklist (principal, blocked_until) VALUES (?, ?)
            ON CONFLICT(principal) DO UPDATE SET blocked_until = excluded.blocked_until
            """,
            (principal, blocked_until),
        )
        return False
    return True


def cleanup(conn: sqlite3.Connection) -> None:
    """Remove stale counter buckets (older than 2 minutes)."""
    cutoff = _now_ms() // 60000 - 2
    conn.execute("DELETE FROM rate_counters WHERE minute_bucket < ?", (cutoff,))
