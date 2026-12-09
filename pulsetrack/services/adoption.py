"""Feature adoption analytics.

Adoption(week) = unique users triggering ANY of the feature's events that week
divided by the total active users that week. Weeks are ISO weeks (Monday start)
bucketed in UTC.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Dict, List

from ..errors import ApiError
from .features import get_feature

MS_PER_DAY = 86400000


def _now_ms() -> int:
    return int(time.time() * 1000)


def _week_expr(col: str = "ts") -> str:
    # ISO year-week, Monday based, in UTC.
    return f"strftime('%Y-W%W', {col} / 1000, 'unixepoch')"


def feature_adoption(
    conn: sqlite3.Connection,
    feature_id: int,
    window_days: int = 30,
    now_ms: int | None = None,
    expected_app_id: int | None = None,
) -> Dict:
    feature = get_feature(conn, feature_id)
    if expected_app_id is not None and feature["app_id"] != expected_app_id:
        raise ApiError(404, "Feature not found")
    app_id = feature["app_id"]
    events = feature["events"]
    now = now_ms if now_ms is not None else _now_ms()
    start_ms = now - window_days * MS_PER_DAY

    placeholders = ",".join("?" for _ in events)
    feature_rows = conn.execute(
        f"""
        SELECT {_week_expr()} AS week, COUNT(DISTINCT user_id_bidx) AS adopters
        FROM events
        WHERE app_id = ? AND is_anomalous = 0 AND ts >= ? AND ts < ?
          AND event_name IN ({placeholders})
        GROUP BY week
        """,
        (app_id, start_ms, now, *events),
    ).fetchall()
    adopters = {r["week"]: r["adopters"] for r in feature_rows}

    active_rows = conn.execute(
        f"""
        SELECT {_week_expr()} AS week, COUNT(DISTINCT user_id_bidx) AS active
        FROM events
        WHERE app_id = ? AND is_anomalous = 0 AND ts >= ? AND ts < ?
        GROUP BY week ORDER BY week
        """,
        (app_id, start_ms, now),
    ).fetchall()

    series: List[Dict] = []
    for r in active_rows:
        week = r["week"]
        active = r["active"]
        adopt = adopters.get(week, 0)
        ratio = (adopt / active) if active > 0 else 0.0
        series.append({
            "week": week,
            "adopters": adopt,
            "active_users": active,
            "adoption_ratio": round(ratio, 4),
            "adoption_pct": round(ratio * 100, 2),
        })

    return {
        "feature_id": feature_id,
        "feature_name": feature["name"],
        "events": events,
        "series": series,
    }
