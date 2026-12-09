"""Idempotent bootstrap: ensure schema, crypto key, admin user, demo app.

Run on every container start (see ``entrypoint.sh``). Safe to run repeatedly;
only absent entities are created. Also enforces the configured data-retention
window automatically on every startup. The demo SDK token secret is never
written to logs; only a short, non-secret prefix is shown for identification.
"""
from __future__ import annotations

import logging
import sys

# Allow `python scripts/create_admin.py` from the repo root.
sys.path.insert(0, ".")

from config import Config  # noqa: E402
from pulsetrack.db import connection as db_connection  # noqa: E402
from pulsetrack.db.migrate import ensure_database  # noqa: E402
from pulsetrack.db.seed import seed  # noqa: E402
from pulsetrack.extensions import init_crypto  # noqa: E402
from pulsetrack.services import retention as retention_svc  # noqa: E402

logger = logging.getLogger("pulsetrack.bootstrap")


def main() -> int:
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config()

    ensure_database(cfg.DB_PATH, cfg.SCHEMA_PATH)
    init_crypto(cfg.KEY_PATH)

    conn = db_connection.connect(cfg.DB_PATH)
    try:
        result = seed(
            conn,
            cfg.BOOTSTRAP_ADMIN_USER,
            cfg.BOOTSTRAP_ADMIN_PASSWORD,
            seed_demo=cfg.SEED_DEMO,
            seed_analyst=cfg.SEED_ANALYST,
            default_retention_days=cfg.DEFAULT_RETENTION_DAYS,
            analyst_user=cfg.BOOTSTRAP_ANALYST_USER,
            analyst_password=cfg.BOOTSTRAP_ANALYST_PASSWORD,
        )
        # Enforce retention automatically at startup (deletes raw events older
        # than the configured window and rebuilds session-derived data).
        purged = retention_svc.purge_old_events(conn)
        conn.commit()
    finally:
        conn.close()

    if result["admin_created"]:
        logger.info("Bootstrap admin '%s' created.", cfg.BOOTSTRAP_ADMIN_USER)
    else:
        logger.info("Bootstrap admin '%s' already present.", cfg.BOOTSTRAP_ADMIN_USER)
    if result.get("analyst_created"):
        logger.info("Bootstrap analyst '%s' created.", cfg.BOOTSTRAP_ANALYST_USER)
    if result.get("demo_token"):
        # Never log the secret. Surface only a short, non-secret prefix.
        token = result["demo_token"]
        logger.info("Demo SDK token created (prefix %s..., shown once via admin UI).",
                    token[:6])
    logger.info("Retention enforced at startup: %s event(s) purged.", purged)
    logger.info("Bootstrap complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
