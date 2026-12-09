"""Event ingestion API (SDK service accounts only).

Authenticated by Bearer SDK token. Accepts a JSON body with an ``events`` array
(batch <= 2000). Returns per-event acceptance results. After a successful batch
sessions are re-stitched for the app so dashboards stay current.
"""
from __future__ import annotations

import logging

from flask import Blueprint, current_app, g, jsonify, request

from ...auth.decorators import api_token_required
from ...db.connection import get_db
from ...errors import ApiError
from ...security.audit import write_audit
from ...services import ingestion, sessionizer

logger = logging.getLogger("pulsetrack.ingest")
bp = Blueprint("ingest", __name__, url_prefix="/api")


@bp.post("/ingest")
@api_token_required
def ingest():
    conn = get_db()
    app_id = g.principal["app_id"]

    payload = request.get_json(silent=True)
    if payload is None or not isinstance(payload, dict):
        raise ApiError(400, "Request body must be a JSON object")
    events = payload.get("events")

    cfg = current_app.config
    result = ingestion.ingest_batch(
        conn, app_id, events,
        max_batch=cfg["MAX_BATCH_SIZE"],
        clock_skew_ms=cfg["CLOCK_SKEW_MS"],
        epoch_floor_ms=cfg["EPOCH_FLOOR_MS"],
    )

    # Re-stitch sessions so downstream analytics reflect the new events.
    if result["accepted"] > 0:
        sessionizer.stitch_for_app(conn, app_id)

    write_audit(
        conn, "events_ingested", target=f"app_id={app_id}",
        detail=f"accepted={result['accepted']} rejected={result['rejected_count']} "
               f"dupes={result['duplicates']}",
    )
    conn.commit()
    logger.info(
        "ingest app_id=%s accepted=%s rejected=%s dupes=%s anomalies=%s",
        app_id, result["accepted"], result["rejected_count"],
        result["duplicates"], result["anomalies"],
    )

    status = 200 if result["rejected_count"] == 0 else 207
    return jsonify(result), status


@bp.get("/health")
def api_health():
    return jsonify({"status": "ok", "correlation_id": g.correlation_id})
