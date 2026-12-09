"""Input sanitization helpers.

Jinja autoescaping handles XSS on output; these helpers provide defense in
depth for values that are stored and later rendered, and parameter coercion
for query strings. All SQL is parameterized elsewhere - never string-built.
"""
from __future__ import annotations

import re
from typing import Optional

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
# Spreadsheet formula-injection prefixes for CSV cells.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def clean_text(value: Optional[str], max_len: int = 512) -> Optional[str]:
    """Strip control characters and clamp length. None passes through."""
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    value = _CONTROL_CHARS.sub("", value).strip()
    return value[:max_len]


def neutralize_csv(value) -> str:
    """Prefix dangerous leading characters to block CSV formula injection."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def parse_int(value, default: int, lo: Optional[int] = None, hi: Optional[int] = None) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        return default
    if lo is not None and result < lo:
        return default
    if hi is not None and result > hi:
        return default
    return result


def require_str(value, field: str, max_len: int = 256) -> str:
    """Validate a required, non-empty string field."""
    from ..errors import ApiError

    if value is None or not isinstance(value, str) or not value.strip():
        raise ApiError(400, f"Missing or invalid field: {field}")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ApiError(400, f"Field too long: {field} (max {max_len})")
    return cleaned
