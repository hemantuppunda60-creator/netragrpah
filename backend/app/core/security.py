"""Security utilities: Argon2 hashing, JWT, TOTP.

Stubs in M-0; full implementation in M-1.
"""

from __future__ import annotations


def hash_password(password: str) -> str:
    """Hash a password with Argon2id.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plain password against an Argon2id hash.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")


def create_access_token(payload: dict) -> str:
    """Create a short-lived JWT access token.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")


def create_refresh_token(payload: dict) -> str:
    """Create a rotating refresh token.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")


def decode_token(token: str) -> dict:
    """Decode and validate a JWT.  Implemented in M-1."""
    raise NotImplementedError("Implemented in M-1")
