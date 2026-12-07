"""
MediMind backend - security primitives.

  * password hashing with bcrypt (never store plaintext)
  * JWT access-token creation and verification

Secrets come from environment variables (see backend/config.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from backend.config import settings


# ------------------------------------------------------------------
# Password hashing (bcrypt)
# ------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt (salt auto-generated)."""
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Constant-time check of a plaintext password against its hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ------------------------------------------------------------------
# JWT access tokens
# ------------------------------------------------------------------


def create_access_token(user_id: int, email: str, role: str = "PATIENT") -> str:
    """Create a signed JWT access token for a user (role embedded for RBAC)."""
    expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + expires_delta,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token_verbose(token: str) -> tuple[dict | None, str | None]:
    """Decode and verify a JWT, explaining why it was rejected.

    Returns ``(payload, None)`` for a valid token and ``(None, reason)``
    where reason is ``"expired"`` or ``"invalid"``. Clients need the
    difference: an expired session is a normal end-of-session, while an
    invalid signature/token is a security event.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None, "expired"
    except jwt.InvalidTokenError:
        return None, "invalid"

    if not payload.get("sub"):
        return None, "invalid"
    return payload, None


def decode_access_token(token: str) -> dict | None:
    """Decode and verify a JWT; returns the payload or None if unusable."""
    payload, _reason = decode_access_token_verbose(token)
    return payload
