"""Application logging configuration.

Logs go to stdout so they are captured by ``docker compose logs``. Each line
carries the request correlation id when available for end-to-end tracing.
"""
from __future__ import annotations

import logging
import sys

from flask import g, has_request_context


class CorrelationFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = (
            getattr(g, "correlation_id", "-") if has_request_context() else "-"
        )
        return True


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if getattr(root, "_pulsetrack_configured", False):
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s [%(name)s] [corr=%(correlation_id)s] %(message)s"
        )
    )
    handler.addFilter(CorrelationFilter())

    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root._pulsetrack_configured = True
