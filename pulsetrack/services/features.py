"""Feature definition CRUD (a feature is a named collection of event names)."""
from __future__ import annotations

import sqlite3
import time
from typing import List

from ..errors import ApiError
from ..validation.sanitize import require_str


def _now_ms() -> int:
    return int(time.time() * 1000)


def create_feature(conn: sqlite3.Connection, app_id: int, name: str, event_names: List[str]) -> int:
    name = require_str(name, "name", max_len=128)
    events = [e.strip() for e in (event_names or []) if e and e.strip()]
    if not events:
        raise ApiError(400, "A feature requires at least one event")
    exists = conn.execute(
        "SELECT id FROM features WHERE app_id = ? AND name = ?", (app_id, name)
    ).fetchone()
    if exists:
        raise ApiError(409, f"Feature '{name}' already exists")
    cur = conn.execute(
        "INSERT INTO features (app_id, name, created_at) VALUES (?, ?, ?)",
        (app_id, name, _now_ms()),
    )
    fid = cur.lastrowid
    for ev in set(events):
        conn.execute(
            "INSERT INTO feature_events (feature_id, event_name) VALUES (?, ?)",
            (fid, ev),
        )
    return fid


def list_features(conn: sqlite3.Connection, app_id: int) -> List[dict]:
    rows = conn.execute(
        "SELECT * FROM features WHERE app_id = ? ORDER BY created_at DESC", (app_id,)
    ).fetchall()
    out = []
    for r in rows:
        evs = conn.execute(
            "SELECT event_name FROM feature_events WHERE feature_id = ? ORDER BY event_name",
            (r["id"],),
        ).fetchall()
        out.append({
            "id": r["id"], "name": r["name"],
            "events": [e["event_name"] for e in evs],
        })
    return out


def get_feature(conn: sqlite3.Connection, feature_id: int) -> dict:
    r = conn.execute("SELECT * FROM features WHERE id = ?", (feature_id,)).fetchone()
    if r is None:
        raise ApiError(404, "Feature not found")
    evs = conn.execute(
        "SELECT event_name FROM feature_events WHERE feature_id = ?", (feature_id,)
    ).fetchall()
    return {
        "id": r["id"], "app_id": r["app_id"], "name": r["name"],
        "events": [e["event_name"] for e in evs],
    }


def delete_feature(conn: sqlite3.Connection, feature_id: int) -> None:
    get_feature(conn, feature_id)
    conn.execute("DELETE FROM features WHERE id = ?", (feature_id,))
