"""Session replay - chronological reconstruction of a single session.

Returns the session's events ordered by timestamp ascending, each rendered with
a 12-hour human-readable timestamp and sensitive fields masked according to the
viewer's role tier.
"""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Dict, List, Optional

from ..errors import ApiError
from ..extensions import get_crypto
from ..security.masking import mask_properties, mask_value


def _fmt_12h(ts_ms: int) -> str:
    lt = time.gmtime(ts_ms / 1000)
    # 12-hour clock with AM/PM, e.g. "3:07:45 PM".
    hour = lt.tm_hour % 12 or 12
    ampm = "AM" if lt.tm_hour < 12 else "PM"
    return f"{hour}:{lt.tm_min:02d}:{lt.tm_sec:02d} {ampm}"


def _fmt_date(ts_ms: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts_ms / 1000))


def list_sessions(conn: sqlite3.Connection, app_id: int, limit: int = 50) -> List[Dict]:
    rows = conn.execute(
        """
        SELECT session_key, started_at, ended_at, event_count, duration_ms
        FROM sessions WHERE app_id = ? ORDER BY started_at DESC LIMIT ?
        """,
        (app_id, limit),
    ).fetchall()
    out = []
    for r in rows:
        out.append({
            "session_key": r["session_key"],
            "started_at_label": f"{_fmt_date(r['started_at'])} {_fmt_12h(r['started_at'])}",
            "event_count": r["event_count"],
            "duration_label": _format_duration(r["duration_ms"]),
        })
    return out


def session_stream(
    conn: sqlite3.Connection,
    app_id: int,
    session_key: str,
    viewer_tier: int,
) -> Dict:
    """Reconstruct a stitched session as a masked, chronological event stream."""
    sess = conn.execute(
        "SELECT * FROM sessions WHERE app_id = ? AND session_key = ?",
        (app_id, session_key),
    ).fetchone()
    if sess is None:
        raise ApiError(404, "Session not found")

    # The session covers one user over [started_at, ended_at].
    rows = conn.execute(
        """
        SELECT * FROM events
        WHERE app_id = ? AND user_id_bidx = ? AND is_anomalous = 0
          AND ts >= ? AND ts <= ?
        ORDER BY ts ASC, id ASC
        """,
        (app_id, sess["user_id_bidx"], sess["started_at"], sess["ended_at"]),
    ).fetchall()

    crypto = get_crypto()
    stream: List[Dict] = []
    user_label: Optional[str] = None
    for r in rows:
        if user_label is None:
            user_label = mask_value(crypto.decrypt(r["user_id_enc"]), viewer_tier)
        device = mask_value(crypto.decrypt(r["device_model_enc"]), viewer_tier) \
            if r["device_model_enc"] else ""
        props = {}
        if r["properties_enc"]:
            try:
                props = mask_properties(json.loads(crypto.decrypt(r["properties_enc"])), viewer_tier)
            except (ValueError, TypeError):
                props = {}
        stream.append({
            "time_label": _fmt_12h(r["ts"]),
            "event_name": r["event_name"],
            "screen_name": r["screen_name"] or "",
            "platform": r["platform"] or "",
            "device_model": device,
            "os_version": r["os_version"] or "",
            "app_version": r["app_version"] or "",
            "properties": props,
        })

    return {
        "session_key": session_key,
        "user": user_label or "",
        "date_label": _fmt_date(sess["started_at"]),
        "started_label": _fmt_12h(sess["started_at"]),
        "ended_label": _fmt_12h(sess["ended_at"]),
        "duration_label": _format_duration(sess["duration_ms"]),
        "event_count": sess["event_count"],
        "events": stream,
    }


def _format_duration(ms: int) -> str:
    seconds = int(round(ms / 1000))
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}m {secs:02d}s"
