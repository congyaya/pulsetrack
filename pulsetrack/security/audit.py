"""Audit logging with correlation ids.

Every security-relevant action (auth, config change, export, token rotation,
ingestion) is recorded with the request's correlation id for traceability.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from typing import Optional

from flask import g, request

logger = logging.getLogger("pulsetrack.audit")


def correlation_id() -> str:
    return getattr(g, "correlation_id", "-")


def write_audit(
    conn: sqlite3.Connection,
    action: str,
    target: Optional[str] = None,
    detail: Optional[str] = None,
    actor_type: Optional[str] = None,
    actor_id: Optional[str] = None,
) -> None:
    """Persist an audit row and emit a structured log line."""
    if actor_type is None:
        principal = getattr(g, "principal", None)
        if principal and principal.get("kind") == "user":
            actor_type = "user"
            actor_id = str(principal.get("user_id"))
        elif principal and principal.get("kind") == "sdk":
            actor_type = "sdk"
            actor_id = str(principal.get("token_id"))
        else:
            actor_type = "system"

    ip = request.remote_addr if request else None
    conn.execute(
        """
        INSERT INTO audit_log
            (ts, correlation_id, actor_type, actor_id, action, target, detail, ip)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(time.time() * 1000),
            correlation_id(),
            actor_type,
            actor_id,
            action,
            target,
            detail,
            ip,
        ),
    )
    logger.info(
        "audit action=%s target=%s actor=%s/%s corr=%s",
        action, target, actor_type, actor_id, correlation_id(),
    )
