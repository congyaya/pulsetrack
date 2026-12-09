"""SQLite connection management.

Provides a request-scoped connection (via Flask's ``g``) plus a standalone
connection factory for background scripts and tests. PRAGMAs enable WAL,
foreign keys, and a busy timeout so concurrent readers/writers behave well in
a single-process deployment.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from flask import current_app, g


def _configure(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA synchronous=NORMAL;")


def connect(db_path: str) -> sqlite3.Connection:
    """Open a configured connection to ``db_path`` (creates the file if absent)."""
    conn = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    _configure(conn)
    return conn


def get_db() -> sqlite3.Connection:
    """Return the request-scoped connection, opening one on first use."""
    if "db" not in g:
        g.db = connect(current_app.config["DB_PATH"])
    return g.db


def close_db(_exc: Optional[BaseException] = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
