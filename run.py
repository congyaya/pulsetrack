"""Production launcher: serve the WSGI app with waitress.

This is the process the container runs (`python run.py`). Host/port come from
configuration with safe defaults so `docker compose up` needs no extra setup.
"""
from __future__ import annotations

import logging

from waitress import serve

from config import Config
from pulsetrack import create_app

logger = logging.getLogger("pulsetrack.run")


def main() -> None:
    cfg = Config()
    app = create_app(cfg)
    logger.info("Serving PulseTrack on http://%s:%s (waitress)", cfg.HOST, cfg.PORT)
    serve(app, host=cfg.HOST, port=cfg.PORT, threads=8, ident="PulseTrack")


if __name__ == "__main__":
    main()
