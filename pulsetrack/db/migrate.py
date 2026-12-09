"""Idempotent schema application and migrations.

The schema uses ``CREATE TABLE IF NOT EXISTS`` throughout, so applying it
repeatedly is safe. A ``schema_version`` row records the applied version for
future migration logic.
"""
from __future__ import annotations

import os
import sqlite3
import time

SCHEMA_VERSION = 1


def apply_schema(conn: sqlite3.Connection, schema_path: str) -> None:
    """Execute the DDL script and stamp the schema version."""
    with open(schema_path, "r", encoding="utf-8") as fh:
        conn.executescript(fh.read())

    row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
    current = row["v"] if row and row["v"] is not None else 0
    if current < SCHEMA_VERSION:
        conn.execute(
            "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, int(time.time() * 1000)),
        )


def ensure_database(db_path: str, schema_path: str) -> None:
    """Create the database file (and parent dir) and apply the schema."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON;")
        apply_schema(conn, schema_path)
        conn.commit()
    finally:
        conn.close()
