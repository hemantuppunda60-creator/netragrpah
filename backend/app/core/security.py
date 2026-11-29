"""Security utilities: Argon2id hashing, JWT, TOTP."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import get_settings

_ph = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


# ── Password ──────────────────────────────────────────────────────────────────


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _ph.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if plain matches the Argon2id hash."""
    try:
        return _ph.verify(hashed, plain)
    except VerifyMismatchError:
        return False


# ── JWT ───────────────────────────────────────────────────────────────────────


def create_access_token(
    *,
    sub: str,
    role: str,
    branch: str | None,
    tv: int,
) -> tuple[str, datetime]:
    """Create a 15-minute HS256 JWT access token.

    Returns (token_string, expires_at_utc).
    """
    settings = get_settings()
    now = datetime.now(tz=UTC)
    exp = now + timedelta(minutes=settings.ACCESS_TOKEN_MINUTES)
    payload = {
        "sub": sub,
        "role": role,
        "branch": branch,
        "tv": tv,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "scope": "access",
    }
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")
    return token, exp


def create_mfa_token(*, sub: str) -> str:
    """Create a 5-minute MFA-scoped JWT."""
    settings = get_settings()
    now = datetime.now(tz=UTC)
    exp = now + timedelta(minutes=5)
    payload = {
        "sub": sub,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "scope": "mfa",
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT. Raises jwt.PyJWTError on failure."""
    settings = get_settings()
    return jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])


# ── Refresh token ─────────────────────────────────────────────────────────────


def generate_refresh_token() -> str:
    """Generate a 48-byte URL-safe opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """Return SHA-256 hex digest of the opaque refresh token."""
    return hashlib.sha256(token.encode()).hexdigest()


# ── TOTP ──────────────────────────────────────────────────────────────────────


def generate_totp_secret() -> str:
    """Generate a base32 TOTP secret."""
    return pyotp.random_base32()


def get_totp_uri(secret: str, officer_id: str) -> str:
    """Return an otpauth:// URL for QR code display."""
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=officer_id, issuer_name="NetraGraph")


def verify_totp(secret: str, code: str, *, demo_mode: bool = False) -> bool:
    """Verify a 6-digit TOTP code (window=1 to allow 30-second clock drift)."""
    if demo_mode and code == "123456":
        return True
    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=1)
