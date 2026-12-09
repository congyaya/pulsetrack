"""First-boot seeding: bootstrap admin user, demo app, retention defaults.

Idempotent - safe to run on every startup. Only creates entities that are
absent so existing data is never overwritten.
"""
from __future__ import annotations

import logging
import sqlite3
import time

from ..security import passwords
from ..services import apps as apps_svc
from ..services import retention as retention_svc

logger = logging.getLogger("pulsetrack.seed")


def _now_ms() -> int:
    return int(time.time() * 1000)


def seed(
    conn: sqlite3.Connection,
    admin_user: str,
    admin_password: str,
    *,
    seed_demo: bool = True,
    seed_analyst: bool = True,
    default_retention_days: int = 90,
    analyst_user: str = "analyst",
    analyst_password: str = "AnalystPass1",
) -> dict:
    result = {
        "admin_created": False,
        "analyst_created": False,
        "demo_app_id": None,
        "demo_token": None,
    }

    # Bootstrap admin (full view tier).
    existing = conn.execute(
        "SELECT id FROM users WHERE username = ?", (admin_user,)
    ).fetchone()
    if existing is None:
        conn.execute(
            """
            INSERT INTO users (username, password_hash, role, view_tier, created_at)
            VALUES (?, ?, 'admin', 3, ?)
            """,
            (admin_user, passwords.hash_password(admin_password), _now_ms()),
        )
        result["admin_created"] = True
        logger.info("Seeded bootstrap admin user '%s'", admin_user)

    # Bootstrap analyst (read-only, restricted view tier). Provisioned at startup
    # like the admin, gated by its own flag and independent of demo seeding, so a
    # non-demo deployment still gets a usable Analyst login out of the box.
    if seed_analyst:
        existing_analyst = conn.execute(
            "SELECT id FROM users WHERE username = ?", (analyst_user,)
        ).fetchone()
        if existing_analyst is None:
            conn.execute(
                """
                INSERT INTO users (username, password_hash, role, view_tier, created_at)
                VALUES (?, ?, 'analyst', 1, ?)
                """,
                (analyst_user, passwords.hash_password(analyst_password), _now_ms()),
            )
            result["analyst_created"] = True
            logger.info("Seeded bootstrap analyst user '%s'", analyst_user)

    # Retention defaults.
    retention_svc.get_config(conn, default_retention_days)

    # Demo app + token.
    if seed_demo:
        demo = conn.execute("SELECT id FROM apps WHERE name = ?", ("Demo Mobile App",)).fetchone()
        if demo is None:
            app_id = apps_svc.register_app(conn, "Demo Mobile App", "iOS")
            token = apps_svc.create_token(conn, app_id)
            result["demo_app_id"] = app_id
            result["demo_token"] = token["token"]
            logger.info("Seeded demo app id=%s with SDK token", app_id)
        else:
            result["demo_app_id"] = demo["id"]

    conn.commit()
    return result
