"""Field-level encryption and blind indexing.

Sensitive fields (user identifiers, device models, custom properties) are
encrypted at rest with AES-256-GCM. A separate HKDF-derived HMAC key produces
a deterministic *blind index* so equality grouping/joins remain possible
without decrypting the ciphertext.

Blob layout: ``key_id (1 byte) || nonce (12 bytes) || ciphertext+tag``.
"""
from __future__ import annotations

import hmac
import os
from hashlib import sha256
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes

KEY_ID = 1
NONCE_LEN = 12
MASTER_KEY_LEN = 32  # AES-256


def load_or_create_key(key_path: str) -> bytes:
    """Load the 32-byte master key, generating it on first boot (mode 0600)."""
    if os.path.exists(key_path):
        with open(key_path, "rb") as fh:
            key = fh.read()
        if len(key) != MASTER_KEY_LEN:
            raise ValueError("Master key file is corrupt (wrong length)")
        return key

    os.makedirs(os.path.dirname(os.path.abspath(key_path)), exist_ok=True)
    key = os.urandom(MASTER_KEY_LEN)
    # Write atomically with restrictive permissions.
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, key)
    finally:
        os.close(fd)
    return key


class FieldCrypto:
    """Encrypts/decrypts fields and computes blind indexes."""

    def __init__(self, master_key: bytes):
        if len(master_key) != MASTER_KEY_LEN:
            raise ValueError("Master key must be 32 bytes")
        self._master = master_key
        # Derive an independent AEAD key and blind-index key from the master.
        self._aead_key = self._derive(b"pulsetrack-aead-v1", MASTER_KEY_LEN)
        self._bidx_key = self._derive(b"pulsetrack-blind-index-v1", MASTER_KEY_LEN)
        self._aead = AESGCM(self._aead_key)

    def _derive(self, info: bytes, length: int) -> bytes:
        hkdf = HKDF(algorithm=hashes.SHA256(), length=length, salt=None, info=info)
        return hkdf.derive(self._master)

    # -- Encryption -----------------------------------------------------------
    def encrypt(self, plaintext: Optional[str]) -> Optional[bytes]:
        if plaintext is None:
            return None
        nonce = os.urandom(NONCE_LEN)
        ct = self._aead.encrypt(nonce, plaintext.encode("utf-8"), None)
        return bytes([KEY_ID]) + nonce + ct

    def decrypt(self, blob: Optional[bytes]) -> Optional[str]:
        if blob is None:
            return None
        if len(blob) < 1 + NONCE_LEN + 16:
            raise ValueError("Ciphertext blob too short")
        key_id = blob[0]
        if key_id != KEY_ID:
            raise ValueError(f"Unknown key id {key_id}")
        nonce = blob[1:1 + NONCE_LEN]
        ct = blob[1 + NONCE_LEN:]
        return self._aead.decrypt(nonce, ct, None).decode("utf-8")

    # -- Blind index ----------------------------------------------------------
    def blind_index(self, value: Optional[str]) -> Optional[str]:
        """Deterministic, search-stable HMAC of ``value`` (hex)."""
        if value is None:
            return None
        return hmac.new(self._bidx_key, value.encode("utf-8"), sha256).hexdigest()

    def token_hash(self, secret: str) -> str:
        """HMAC of an SDK token secret (kept distinct from blind index)."""
        return hmac.new(
            self._derive(b"pulsetrack-token-v1", MASTER_KEY_LEN),
            secret.encode("utf-8"),
            sha256,
        ).hexdigest()
