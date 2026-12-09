"""Deterministic concurrency coverage for ingest dedup/idempotency.

Multiple threads, each on its own SQLite connection, post the *same* event
simultaneously. The UNIQUE dedup index must guarantee exactly one stored row and
exactly one ``accepted`` across all workers, with the rest counted as duplicates
- so an offline client re-flushing its queue concurrently cannot double-count.
"""
import threading
from concurrent.futures import ThreadPoolExecutor

from pulsetrack.db import connection as db_connection
from pulsetrack.services import ingestion

_WORKERS = 8


def _event():
    # A single fixed identity so every worker computes the same dedup hash.
    return {"event_name": "concurrent_open", "ts": 1_700_000_222_000,
            "session_id": "csess", "user_id": "cuser"}


def test_concurrent_ingest_is_idempotent(app):
    app_id = app.config["DEMO_APP_ID"]
    cfg = app.config
    barrier = threading.Barrier(_WORKERS)

    def worker():
        conn = db_connection.connect(cfg["DB_PATH"])
        try:
            # Release all workers together to maximize the write-contention window.
            barrier.wait()
            return ingestion.ingest_batch(
                conn, app_id, [_event()],
                max_batch=cfg["MAX_BATCH_SIZE"],
                clock_skew_ms=cfg["CLOCK_SKEW_MS"],
                epoch_floor_ms=cfg["EPOCH_FLOOR_MS"],
            )
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        results = [f.result() for f in [pool.submit(worker) for _ in range(_WORKERS)]]

    total_accepted = sum(r["accepted"] for r in results)
    total_duplicates = sum(r["duplicates"] for r in results)
    assert total_accepted == 1, f"expected exactly one accepted, got {total_accepted}"
    assert total_duplicates == _WORKERS - 1

    conn = db_connection.connect(cfg["DB_PATH"])
    try:
        stored = conn.execute(
            "SELECT COUNT(*) AS c FROM events WHERE app_id = ? AND event_name = ?",
            (app_id, "concurrent_open"),
        ).fetchone()["c"]
    finally:
        conn.close()
    assert stored == 1
