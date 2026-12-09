"""Manual retention purge (cron-friendly).

Deletes raw events older than the configured retention threshold and prints
the number of rows removed. Honors the same configuration as the admin UI.
"""
from __future__ import annotations

import logging
import sys

sys.path.insert(0, ".")

from config import Config  # noqa: E402
from pulsetrack.db import connection as db_connection  # noqa: E402
from pulsetrack.db.migrate import ensure_database  # noqa: E402
from pulsetrack.extensions import init_crypto  # noqa: E402
from pulsetrack.services import retention as retention_svc  # noqa: E402

logger = logging.getLogger("pulsetrack.purge")


def main() -> int:
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config()
    ensure_database(cfg.DB_PATH, cfg.SCHEMA_PATH)
    init_crypto(cfg.KEY_PATH)
    conn = db_connection.connect(cfg.DB_PATH)
    try:
        deleted = retention_svc.purge_old_events(conn)
        conn.commit()
    finally:
        conn.close()
    logger.info("Retention purge complete: %s event(s) deleted.", deleted)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
