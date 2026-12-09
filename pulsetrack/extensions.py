"""Shared singletons initialised once per application.

Currently holds the :class:`FieldCrypto` instance, which is keyed by the master
key loaded from the instance directory. Kept separate from the app factory to
avoid import cycles between blueprints/services and ``__init__``.
"""
from __future__ import annotations

from typing import Optional

from .security.crypto import FieldCrypto, load_or_create_key

_crypto: Optional[FieldCrypto] = None


def init_crypto(key_path: str) -> FieldCrypto:
    global _crypto
    key = load_or_create_key(key_path)
    _crypto = FieldCrypto(key)
    return _crypto


def get_crypto() -> FieldCrypto:
    if _crypto is None:
        raise RuntimeError("FieldCrypto not initialised; call init_crypto() first")
    return _crypto
