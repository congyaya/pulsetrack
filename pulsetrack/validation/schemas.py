"""Per-event ingestion validation.

Validation runs independently per event so malformed entries are rejected
individually while valid siblings persist. Returns a normalized event dict or
raises :class:`EventValidationError` with a specific reason.
"""
from __future__ import annotations

from typing import Any, Dict

MAX_PROPERTIES = 50
MAX_EVENT_NAME_LEN = 128
MAX_STR_LEN = 512
# Property values must be JSON scalars; string values are capped to keep stored
# payloads bounded.
MAX_PROP_VALUE_LEN = 1024
REQUIRED_FIELDS = ("event_name", "ts", "session_id", "user_id")
OPTIONAL_STR_FIELDS = (
    "app_version", "platform", "device_model", "os_version", "screen_name",
)


class EventValidationError(ValueError):
    """Raised when a single event fails validation."""


def _check_str(value: Any, field: str, max_len: int = MAX_STR_LEN, required: bool = True) -> str:
    if value is None:
        if required:
            raise EventValidationError(f"missing required field '{field}'")
        return None
    if not isinstance(value, str):
        raise EventValidationError(f"field '{field}' must be a string")
    value = value.strip()
    if required and not value:
        raise EventValidationError(f"field '{field}' must not be empty")
    if len(value) > max_len:
        raise EventValidationError(f"field '{field}' exceeds {max_len} chars")
    return value


def validate_event(raw: Any) -> Dict[str, Any]:
    """Validate and normalize a single event. Raise on any violation."""
    if not isinstance(raw, dict):
        raise EventValidationError("event must be a JSON object")

    for field in REQUIRED_FIELDS:
        if field not in raw or raw[field] is None:
            raise EventValidationError(f"missing required field '{field}'")

    event_name = _check_str(raw.get("event_name"), "event_name", MAX_EVENT_NAME_LEN)

    ts = raw.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, int):
        raise EventValidationError("field 'ts' must be an integer epoch-ms")
    if ts <= 0:
        raise EventValidationError("field 'ts' must be positive")

    session_id = _check_str(raw.get("session_id"), "session_id", 256)
    user_id = _check_str(raw.get("user_id"), "user_id", 256)

    normalized: Dict[str, Any] = {
        "event_name": event_name,
        "ts": ts,
        "session_id": session_id,
        "user_id": user_id,
    }
    for field in OPTIONAL_STR_FIELDS:
        normalized[field] = _check_str(raw.get(field), field, required=False)

    props = raw.get("properties", {})
    if props is None:
        props = {}
    if not isinstance(props, dict):
        raise EventValidationError("field 'properties' must be a JSON object")
    if len(props) > MAX_PROPERTIES:
        raise EventValidationError(
            f"too many properties ({len(props)} > {MAX_PROPERTIES})"
        )
    for key, val in props.items():
        if not isinstance(key, str):
            raise EventValidationError("property keys must be strings")
        # Booleans are a subclass of int and are valid JSON scalars.
        if val is not None and not isinstance(val, (str, int, float, bool)):
            raise EventValidationError(
                f"property '{key}' value must be a JSON scalar "
                "(string, number, boolean, or null)"
            )
        if isinstance(val, str) and len(val) > MAX_PROP_VALUE_LEN:
            raise EventValidationError(
                f"property '{key}' value exceeds {MAX_PROP_VALUE_LEN} chars"
            )
    normalized["properties"] = props

    return normalized
