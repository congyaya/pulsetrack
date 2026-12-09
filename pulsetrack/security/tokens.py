"""SDK API token generation and parsing.

Token format presented to clients: ``pt_<prefix>_<secret>``. Only the HMAC of
the full ``pt_<prefix>_<secret>`` string is persisted (see crypto.token_hash),
so a leaked database never reveals usable tokens.
"""
from __future__ import annotations

import secrets
from typing import Optional, Tuple

TOKEN_PREFIX = "pt"


def generate_token() -> Tuple[str, str]:
    """Return (display_prefix, full_token). The full token is shown once."""
    prefix = secrets.token_hex(4)          # 8 hex chars, safe to display
    secret = secrets.token_urlsafe(32)     # high-entropy secret
    full = f"{TOKEN_PREFIX}_{prefix}_{secret}"
    return prefix, full


def parse_bearer(header_value: Optional[str]) -> Optional[str]:
    """Extract the raw token from an ``Authorization: Bearer <token>`` header."""
    if not header_value:
        return None
    parts = header_value.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    if not token.startswith(f"{TOKEN_PREFIX}_"):
        return None
    return token
