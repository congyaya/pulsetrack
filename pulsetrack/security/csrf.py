"""CSRF protection using a per-session secret (double-submit token).

The token is ``HMAC(session_csrf_secret, session_id)`` rendered into every page
(meta tag + hidden field) and echoed back by browsers via the ``X-CSRF-Token``
header (HTMX) or a form field. SDK Bearer endpoints are exempt because they do
not rely on ambient cookie authentication.
"""
from __future__ import annotations

import hmac
from hashlib import sha256

CSRF_HEADER = "X-CSRF-Token"
CSRF_FIELD = "csrf_token"


def make_token(csrf_secret: str, session_id: str) -> str:
    return hmac.new(
        csrf_secret.encode("utf-8"), session_id.encode("utf-8"), sha256
    ).hexdigest()


def verify_token(csrf_secret: str, session_id: str, candidate: str) -> bool:
    if not candidate:
        return False
    expected = make_token(csrf_secret, session_id)
    return hmac.compare_digest(expected, candidate)
