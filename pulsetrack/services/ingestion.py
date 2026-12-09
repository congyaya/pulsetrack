"""Event ingestion service.

Accepts batches of up to ``MAX_BATCH_SIZE`` events. Each event is validated
independently: invalid events are rejected with a reason while valid siblings
persist. Sensitive fields are encrypted on write. An idempotent dedup hash
provides conflict-merge semantics so an offline client re-flushing its queue
cannot create duplicates. Out-of-range timestamps are flagged as anomalous
(and excluded from analytics) rather than rejected.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from typing import Any, Dict, List

from ..errors import ApiError
from ..extensions import get_crypto
from ..validation.schemas import EventValidationError, validate_event


def _now_ms() -> int:
    return int(time.time() * 1000)


def _dedup_hash(app_id: int, ev: Dict[str, Any]) -> str:
    raw = f"{app_id}|{ev['user_id']}|{ev['session_id']}|{ev['event_name']}|{ev['ts']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_anomalous(ts: int, now: int, *, skew_ms: int, floor_ms: int) -> bool:
    return ts > now + skew_ms or ts < floor_ms


def ingest_batch(
    conn: sqlite3.Connection,
    app_id: int,
    events: Any,
    *,
    max_batch: int,
    clock_skew_ms: int,
    epoch_floor_ms: int,
) -> Dict[str, Any]:
    """Validate and persist a batch. Returns accepted/rejected/duplicate counts."""
    if not isinstance(events, list):
        raise ApiError(400, "'events' must be a list")
    if len(events) == 0:
        raise ApiError(400, "'events' must not be empty")
    if len(events) > max_batch:
        raise ApiError(413, f"Batch too large ({len(events)} > {max_batch})")

    crypto = get_crypto()
    now = _now_ms()
    accepted = 0
    duplicates = 0
    anomalies = 0
    rejected: List[Dict[str, Any]] = []

    for index, raw in enumerate(events):
        try:
            ev = validate_event(raw)
        except EventValidationError as exc:
            rejected.append({"index": index, "reason": str(exc)})
            continue

        anomalous = _is_anomalous(
            ev["ts"], now, skew_ms=clock_skew_ms, floor_ms=epoch_floor_ms
        )
        if anomalous:
            anomalies += 1

        dedup = _dedup_hash(app_id, ev)
        props_json = json.dumps(ev["properties"], separators=(",", ":"), sort_keys=True)

        cur = conn.execute(
            """
            INSERT OR IGNORE INTO events
                (app_id, event_name, ts, session_id, user_id_enc, user_id_bidx,
                 app_version, platform, device_model_enc, os_version, screen_name,
                 properties_enc, ingested_at, dedup_hash, is_anomalous)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                app_id,
                ev["event_name"],
                ev["ts"],
                ev["session_id"],
                crypto.encrypt(ev["user_id"]),
                crypto.blind_index(ev["user_id"]),
                ev["app_version"],
                ev["platform"],
                crypto.encrypt(ev["device_model"]),
                ev["os_version"],
                ev["screen_name"],
                crypto.encrypt(props_json),
                now,
                dedup,
                1 if anomalous else 0,
            ),
        )
        if cur.rowcount == 0:
            duplicates += 1  # conflict-merge: identical event already stored
        else:
            accepted += 1

    return {
        "accepted": accepted,
        "rejected": rejected,
        "rejected_count": len(rejected),
        "duplicates": duplicates,
        "anomalies": anomalies,
        "received": len(events),
    }
