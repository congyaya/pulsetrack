"""Password hashing and policy enforcement (bcrypt)."""
from __future__ import annotations

import bcrypt

MIN_LENGTH = 8


def validate_policy(password: str) -> None:
    """Raise ValueError if the password violates the minimum-length policy."""
    if password is None or len(password) < MIN_LENGTH:
        raise ValueError(f"Password must be at least {MIN_LENGTH} characters")


def hash_password(password: str) -> str:
    validate_policy(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
