"""Funnel conversion analysis.

For ordered steps s1..sn (n <= 10): for each user, find the earliest event for
s1; for each subsequent step k, require the earliest matching event with
``ts >= t_{k-1}`` (strict monotonic progression). ``reached[k]`` is the count of
users satisfying through step k. Conversion(k) = reached[k] / reached[k-1]
(step 1 = 100%); drop-off(k) = 1 - conversion(k).
"""
from __future__ import annotations

import sqlite3
import time
from typing import Dict, List

from ..errors import ApiError

MAX_STEPS = 10
MS_PER_DAY = 86400000


def _now_ms() -> int:
    return int(time.time() * 1000)


def funnel_conversion(
    conn: sqlite3.Connection,
    app_id: int,
    steps: List[str],
    window_days: int = 30,
    now_ms: int | None = None,
) -> Dict:
    if not steps:
        raise ApiError(400, "Funnel requires at least one step")
    if len(steps) > MAX_STEPS:
        raise ApiError(400, f"Funnel supports at most {MAX_STEPS} steps")

    now = now_ms if now_ms is not None else _now_ms()
    start_ms = now - window_days * MS_PER_DAY

    # Per-user earliest timestamp for each step event, within window.
    # Build: {user: {step_event: earliest_ts}}
    placeholders = ",".join("?" for _ in steps)
    rows = conn.execute(
        f"""
        SELECT user_id_bidx, event_name, MIN(ts) AS first_ts
        FROM events
        WHERE app_id = ? AND is_anomalous = 0 AND ts >= ? AND ts < ?
          AND event_name IN ({placeholders})
        GROUP BY user_id_bidx, event_name
        """,
        (app_id, start_ms, now, *steps),
    ).fetchall()

    user_steps: Dict[str, Dict[str, int]] = {}
    for r in rows:
        user_steps.setdefault(r["user_id_bidx"], {})[r["event_name"]] = r["first_ts"]

    reached = _compute_reached(user_steps, steps, conn, app_id, start_ms, now)
    return _build_result(steps, reached)


def _earliest_after(conn, app_id, user_bidx, event_name, after_ts, end_ts) -> int | None:
    row = conn.execute(
        """
        SELECT MIN(ts) AS t FROM events
        WHERE app_id = ? AND user_id_bidx = ? AND event_name = ?
          AND is_anomalous = 0 AND ts >= ? AND ts < ?
        """,
        (app_id, user_bidx, event_name, after_ts, end_ts),
    ).fetchone()
    return row["t"] if row and row["t"] is not None else None


def _compute_reached(user_steps, steps, conn, app_id, start_ms, end_ms) -> List[int]:
    """Count users reaching each step with monotonic timestamp ordering."""
    reached = [0] * len(steps)
    for user, ev_map in user_steps.items():
        if steps[0] not in ev_map:
            continue
        prev_ts = ev_map[steps[0]]
        reached[0] += 1
        ok = True
        for k in range(1, len(steps)):
            # earliest occurrence of step k at or after prev_ts
            cand = ev_map.get(steps[k])
            if cand is None or cand < prev_ts:
                cand = _earliest_after(conn, app_id, user, steps[k], prev_ts, end_ms)
            if cand is None:
                ok = False
                break
            prev_ts = cand
            reached[k] += 1
        if not ok:
            continue
    return reached


def _build_result(steps: List[str], reached: List[int]) -> Dict:
    out_steps = []
    for k, name in enumerate(steps):
        users = reached[k]
        if k == 0:
            conversion = 1.0 if users > 0 else 0.0
        else:
            prev = reached[k - 1]
            conversion = (users / prev) if prev > 0 else 0.0
        out_steps.append({
            "order": k + 1,
            "event_name": name,
            "users_reached": users,
            "conversion_from_prev": round(conversion, 4),
            "conversion_pct": round(conversion * 100, 2),
            "dropoff_pct": round((1 - conversion) * 100, 2),
        })
    overall = (reached[-1] / reached[0]) if reached and reached[0] > 0 else 0.0
    return {
        "steps": out_steps,
        "overall_conversion_pct": round(overall * 100, 2),
    }
