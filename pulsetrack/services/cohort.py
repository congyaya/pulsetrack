"""Retention cohort analysis (weekly cohorts, Day 1..Day 14 triangular grid).

A user's cohort is the week of their first-ever activity. Cohort size N is the
number of distinct users first-seen that week. Cell(cohort, day d) is the
percentage of the cohort active on the calendar day d days after their
first-seen day (Day 1 = 100% by construction). Cells whose target day is in the
future are omitted, producing the classic triangular grid.
"""
from __future__ import annotations

import sqlite3
import time
from collections import defaultdict
from typing import Dict, List

MS_PER_DAY = 86400000


def _now_ms() -> int:
    return int(time.time() * 1000)


def _day_index(ts: int) -> int:
    """Whole UTC days since epoch."""
    return ts // MS_PER_DAY


def _week_start_day(day_idx: int) -> int:
    """Monday-aligned week-start day index. Epoch day 0 (1970-01-01) was Thursday."""
    # Thursday=0 offset: shift so Monday is the week boundary.
    return day_idx - ((day_idx + 3) % 7)


def retention_triangle(
    conn: sqlite3.Connection,
    app_id: int,
    days: int = 14,
    now_ms: int | None = None,
) -> Dict:
    now = now_ms if now_ms is not None else _now_ms()
    today_idx = _day_index(now)

    # First-seen day per user.
    first_rows = conn.execute(
        """
        SELECT user_id_bidx, MIN(ts) AS first_ts
        FROM events
        WHERE app_id = ? AND is_anomalous = 0
        GROUP BY user_id_bidx
        """,
        (app_id,),
    ).fetchall()
    if not first_rows:
        return {"days": days, "cohorts": []}

    first_seen_day: Dict[str, int] = {r["user_id_bidx"]: _day_index(r["first_ts"]) for r in first_rows}

    # All active (user, day) pairs.
    active_rows = conn.execute(
        """
        SELECT DISTINCT user_id_bidx, CAST(ts / ? AS INTEGER) AS day_idx
        FROM events
        WHERE app_id = ? AND is_anomalous = 0
        """,
        (MS_PER_DAY, app_id),
    ).fetchall()
    active_days: Dict[str, set] = defaultdict(set)
    for r in active_rows:
        active_days[r["user_id_bidx"]].add(r["day_idx"])

    # Group users into weekly cohorts.
    cohort_users: Dict[int, List[str]] = defaultdict(list)
    for user, fday in first_seen_day.items():
        cohort_users[_week_start_day(fday)].append(user)

    cohorts = []
    for week_start in sorted(cohort_users.keys(), reverse=True):
        users = cohort_users[week_start]
        size = len(users)
        cells = []
        for d in range(1, days + 1):
            # Day d means d-1 days after each user's own first-seen day
            # (Day 1 = first-seen day => 100% by construction).
            offset = d - 1
            # Triangular rule: a column is realized only once the cohort week
            # is old enough for that offset to have elapsed for the whole week.
            if week_start + offset > today_idx:
                cells.append(None)  # future -> triangular gap
                continue
            active_count = sum(
                1 for u in users if (first_seen_day[u] + offset) in active_days[u]
            )
            pct = (active_count / size * 100) if size else 0.0
            cells.append(round(pct, 1))
        cohorts.append({
            "cohort_week_start_day": week_start,
            "label": _label(week_start),
            "size": size,
            "cells": cells,
        })

    return {"days": days, "cohorts": cohorts}


def _label(week_start_day: int) -> str:
    ts = week_start_day * MS_PER_DAY
    return time.strftime("%Y-%m-%d", time.gmtime(ts / 1000))
