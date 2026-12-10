"""
JWT and password security utilities - SPEC.md sections 8.1, 15.2.

Two JWT audiences:
  - "customer"  — issued after OTP/secret verification
  - "staff"     — issued after staff email+password login

Tokens are httpOnly cookies (not Authorization headers).
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Literal

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import settings
from app.core.clock import now

ALGORITHM = "HS256"
Audience = Literal["customer", "staff"]

_pwd_ctx = CryptContext(schemes=["sha256_crypt"], deprecated="auto")


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def hash_password(plain: str) -> str:
    return _pwd_ctx.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd_ctx.verify(plain, hashed)


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------

def create_token(
    subject: str,          # customer_id or staff_id (str UUID)
    audience: Audience,
    tenant_id: str,
    extra: dict | None = None,
) -> str:
    """Sign a JWT with the given audience and subject."""
    ttl = timedelta(minutes=settings.SESSION_TTL_MINUTES)
    payload: dict = {
        "sub": subject,
        "aud": audience,
        "tenant": tenant_id,
        "iat": now(),
        "exp": now() + ttl,
        "jti": str(uuid.uuid4()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALGORITHM)


def decode_token(token: str, audience: Audience) -> dict:
    """
    Decode and validate a JWT for the specified audience.
    Raises JWTError on any validation failure.
    """
    return jwt.decode(
        token,
        settings.JWT_SECRET,
        algorithms=[ALGORITHM],
        audience=audience,
    )


# ---------------------------------------------------------------------------
# Cookie helpers
# ---------------------------------------------------------------------------

CUSTOMER_COOKIE = "resolveai_customer"
STAFF_COOKIE = "resolveai_staff"


def cookie_kwargs(secure: bool = False) -> dict:
    """Common kwargs for set_cookie — httpOnly, SameSite=lax."""
    domain = settings.COOKIE_DOMAIN
    kwargs: dict = {
        "httponly": True,
        "samesite": "lax",
        "secure": secure,
        "path": "/",
        "max_age": settings.SESSION_TTL_MINUTES * 60,
    }
    # Host-only cookies work across localhost, 127.0.0.1, and test transports
    if domain and domain != "localhost":
        kwargs["domain"] = domain
    return kwargs
