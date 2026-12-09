"""Shared fixtures for the unit suite.

Each test gets an ephemeral on-disk SQLite database (schema applied) and an
initialized FieldCrypto keyed by a throwaway master key. Tests insert events
directly for deterministic control over timestamps and the anomaly flag.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

# Make the repo root importable (pulsetrack package, config).
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from pulsetrack.db import connection as db_connection  # noqa: E402
from pulsetrack.db.migrate import ensure_database  # noqa: E402
from pulsetrack.extensions import get_crypto, init_crypto  # noqa: E402

SCHEMA_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "pulsetrack", "db", "schema.sql")
)
MS_PER_DAY = 86_400_000


class DB:
    """Convenience wrapper around a test connection."""

    def __init__(self, conn, crypto):
        self.conn = conn
        self.crypto = crypto
        self.app_id = self._create_app("Test App")

    def _create_app(self, name: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO apps (name, platform, created_at) VALUES (?, 'iOS', 0)", (name,)
        )
        return cur.lastrowid

    def add_event(self, user_id, event_name, ts, *, session_id="s",
                  app_id=None, anomalous=0, properties=None, device_model="Pixel 8",
                  screen_name="Home"):
        """Insert a single event row directly (bypasses ingest validation)."""
        app_id = app_id if app_id is not None else self.app_id
        props_json = json.dumps(properties or {}, separators=(",", ":"), sort_keys=True)
        self.conn.execute(
            """
            INSERT INTO events
                (app_id, event_name, ts, session_id, user_id_enc, user_id_bidx,
                 app_version, platform, device_model_enc, os_version, screen_name,
                 properties_enc, ingested_at, dedup_hash, is_anomalous)
            VALUES (?, ?, ?, ?, ?, ?, '1.0', 'iOS', ?, '17', ?, ?, 0, NULL, ?)
            """,
            (
                app_id, event_name, ts, session_id,
                self.crypto.encrypt(user_id), self.crypto.blind_index(user_id),
                self.crypto.encrypt(device_model), screen_name,
                self.crypto.encrypt(props_json), anomalous,
            ),
        )


@pytest.fixture()
def db(tmp_path):
    key_path = str(tmp_path / "test.key")
    db_path = str(tmp_path / "test.db")
    init_crypto(key_path)
    ensure_database(db_path, SCHEMA_PATH)
    conn = db_connection.connect(db_path)
    try:
        yield DB(conn, get_crypto())
    finally:
        conn.close()
