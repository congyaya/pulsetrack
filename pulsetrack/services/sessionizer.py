"""Session stitching.

Groups a user's events into sessions using a 30-minute inactivity window: a new
session starts on the first event or whenever the gap from the previous event
*exceeds* the threshold (exactly 30 minutes stays in the same session). Session
duration is ``last_event_ts - first_event_ts`` (single-event sessions = 0).

Anomalous events are excluded from sessionization so corrupt client clocks do
not distort session boundaries.
"""
from __future__ import annotations

import hashlib
import sqlite3
from typing import List

INACTIVITY_MS = 30 * 60 * 1000


def _session_key(user_bidx: str, started_at: int) -> str:
    return hashlib.sha256(f"{user_bidx}|{started_at}".encode("utf-8")).hexdigest()[:32]


def stitch_for_app(conn: sqlite3.Connection, app_id: int, inactivity_ms: int = INACTIVITY_MS) -> int:
    """Recompute sessions for an app. Returns the number of sessions written."""
    rows = conn.execute(
        """
        SELECT user_id_bidx, ts FROM events
        WHERE app_id = ? AND is_anomalous = 0
        ORDER BY user_id_bidx, ts
        """,
        (app_id,),
    ).fetchall()

    # Clear existing sessions for a clean recompute (idempotent).
    conn.execute("DELETE FROM sessions WHERE app_id = ?", (app_id,))

    sessions = _compute_sessions(rows, inactivity_ms)
    for s in sessions:
        key = _session_key(s["user_id_bidx"], s["started_at"])
        conn.execute(
            """
            INSERT OR REPLACE INTO sessions
                (app_id, session_key, user_id_bidx, started_at, ended_at,
                 event_count, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                app_id, key, s["user_id_bidx"], s["started_at"], s["ended_at"],
                s["event_count"], s["ended_at"] - s["started_at"],
            ),
        )
    return len(sessions)


def _compute_sessions(rows: List[sqlite3.Row], inactivity_ms: int) -> List[dict]:
    """Pure grouping function (unit-testable without a DB write)."""
    sessions: List[dict] = []
    cur_user = None
    cur = None
    prev_ts = None

    for row in rows:
        user = row["user_id_bidx"]
        ts = row["ts"]
        new_user = user != cur_user
        gap_exceeded = prev_ts is not None and (ts - prev_ts) > inactivity_ms

        if new_user or gap_exceeded or cur is None:
            if cur is not None:
                sessions.append(cur)
            cur = {
                "user_id_bidx": user,
                "started_at": ts,
                "ended_at": ts,
                "event_count": 1,
            }
        else:
            cur["ended_at"] = ts
            cur["event_count"] += 1

        cur_user = user
        prev_ts = ts

    if cur is not None:
        sessions.append(cur)
    return sessions
