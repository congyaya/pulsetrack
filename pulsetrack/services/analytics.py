"""Dashboard analytics queries.

Pure functions over a sqlite3 connection, parameterized by app and an explicit
[start_ms, end_ms) range. Days are bucketed by UTC calendar date. Anomalous
events are excluded so corrupt client clocks do not distort metrics.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Dict, List

MS_PER_DAY = 86400000


def _now_ms() -> int:
    return int(time.time() * 1000)


def window_range(window_days: int, now_ms: int | None = None) -> tuple[int, int]:
    now = now_ms if now_ms is not None else _now_ms()
    return now - window_days * MS_PER_DAY, now


def _day_expr(col: str = "ts") -> str:
    # UTC calendar day string from epoch-ms.
    return f"strftime('%Y-%m-%d', {col} / 1000, 'unixepoch')"


def distinct_event_names(conn, app_id, limit: int = 200) -> List[str]:
    """Return the app's event names ordered by frequency (for funnel builders)."""
    rows = conn.execute(
        """
        SELECT event_name, COUNT(*) AS c FROM events
        WHERE app_id = ? GROUP BY event_name ORDER BY c DESC LIMIT ?
        """,
        (app_id, limit),
    ).fetchall()
    return [r["event_name"] for r in rows]


def dau(conn, app_id, start_ms, end_ms) -> List[Dict]:
    """Distinct active users per UTC day."""
    rows = conn.execute(
        f"""
        SELECT {_day_expr()} AS day, COUNT(DISTINCT user_id_bidx) AS dau
        FROM events
        WHERE app_id = ? AND is_anomalous = 0 AND ts >= ? AND ts < ?
        GROUP BY day ORDER BY day
        """,
        (app_id, start_ms, end_ms),
    ).fetchall()
    return [{"day": r["day"], "dau": r["dau"]} for r in rows]


def sessions_per_day(conn, app_id, start_ms, end_ms) -> List[Dict]:
    rows = conn.execute(
        f"""
        SELECT {_day_expr('started_at')} AS day, COUNT(*) AS sessions
        FROM sessions
        WHERE app_id = ? AND started_at >= ? AND started_at < ?
        GROUP BY day ORDER BY day
        """,
        (app_id, start_ms, end_ms),
    ).fetchall()
    return [{"day": r["day"], "sessions": r["sessions"]} for r in rows]


def avg_session_duration(conn, app_id, start_ms, end_ms) -> float:
    """Mean session duration (ms) over sessions started in the window."""
    row = conn.execute(
        """
        SELECT AVG(duration_ms) AS avg_ms
        FROM sessions
        WHERE app_id = ? AND started_at >= ? AND started_at < ?
        """,
        (app_id, start_ms, end_ms),
    ).fetchone()
    return float(row["avg_ms"]) if row and row["avg_ms"] is not None else 0.0


def top_events(conn, app_id, start_ms, end_ms, limit=20) -> List[Dict]:
    rows = conn.execute(
        """
        SELECT event_name, COUNT(*) AS count
        FROM events
        WHERE app_id = ? AND is_anomalous = 0 AND ts >= ? AND ts < ?
        GROUP BY event_name ORDER BY count DESC, event_name ASC
        LIMIT ?
        """,
        (app_id, start_ms, end_ms, limit),
    ).fetchall()
    return [{"event_name": r["event_name"], "count": r["count"]} for r in rows]


def total_active_users(conn, app_id, start_ms, end_ms) -> int:
    row = conn.execute(
        """
        SELECT COUNT(DISTINCT user_id_bidx) AS c
        FROM events
        WHERE app_id = ? AND is_anomalous = 0 AND ts >= ? AND ts < ?
        """,
        (app_id, start_ms, end_ms),
    ).fetchone()
    return row["c"] if row else 0


def dashboard_summary(conn, app_id, window_days, now_ms=None, top_limit=20) -> Dict:
    """Aggregate every dashboard metric for a window in one call."""
    start_ms, end_ms = window_range(window_days, now_ms)
    daily = dau(conn, app_id, start_ms, end_ms)
    spd = sessions_per_day(conn, app_id, start_ms, end_ms)
    avg_ms = avg_session_duration(conn, app_id, start_ms, end_ms)
    return {
        "window_days": window_days,
        "dau_series": daily,
        "sessions_series": spd,
        "avg_session_duration_ms": avg_ms,
        "avg_session_duration_label": _format_duration(avg_ms),
        "top_events": top_events(conn, app_id, start_ms, end_ms, top_limit),
        "active_users": total_active_users(conn, app_id, start_ms, end_ms),
        "total_sessions": sum(p["sessions"] for p in spd),
        "peak_dau": max((p["dau"] for p in daily), default=0),
    }


def _format_duration(ms: float) -> str:
    seconds = int(round(ms / 1000))
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}m {secs:02d}s"
