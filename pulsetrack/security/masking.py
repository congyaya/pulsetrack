"""Role-tier based partial masking of sensitive values for display.

Tier 3 (admin/full) sees raw values; lower tiers see partially masked values.
This is applied at render time only - storage is always encrypted.
"""
from __future__ import annotations

from typing import Optional

FULL_TIER = 3


def mask_value(value: Optional[str], view_tier: int, keep: int = 4, head: int = 4) -> str:
    """Return a masked ``prefix••••suffix`` representation for restricted tiers.

    Full-tier viewers see the raw value. For lower tiers a short head and short
    tail are preserved with the middle replaced by bullets (e.g.
    ``dev_••••1234``). The full original value is never revealed: when the value
    is too short to expose both a head and a tail without showing everything,
    the head is hidden and only a small tail (or nothing) is kept.
    """
    if value is None:
        return ""
    if view_tier >= FULL_TIER:
        return value
    n = len(value)
    if n <= keep:
        # Too short to expose any prefix/suffix safely -> fully masked.
        return "•" * n
    if n <= head + keep:
        # Not enough room for head + middle + tail; hide the head, show a tail.
        return "•" * (n - keep) + value[-keep:]
    return value[:head] + "•" * (n - head - keep) + value[-keep:]


def mask_properties(props: dict, view_tier: int) -> dict:
    """Mask string property values for restricted tiers."""
    if view_tier >= FULL_TIER:
        return props
    masked = {}
    for k, v in props.items():
        if isinstance(v, str):
            masked[k] = mask_value(v, view_tier)
        else:
            masked[k] = v
    return masked
