"""
P2 tests: JWT security utilities — create/decode, audience enforcement,
password hashing, cookie helpers.
SPEC.md section 8.1, 15.2
"""
from __future__ import annotations

import uuid

import pytest
from jose import JWTError

from app.core.security import (
    ALGORITHM,
    create_token,
    decode_token,
    hash_password,
    verify_password,
    cookie_kwargs,
    CUSTOMER_COOKIE,
    STAFF_COOKIE,
)


TENANT = str(uuid.uuid4())
SUBJECT = str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

def test_hash_and_verify():
    hashed = hash_password("correct-horse-battery-staple")
    assert verify_password("correct-horse-battery-staple", hashed)


def test_wrong_password_fails():
    hashed = hash_password("secret")
    assert not verify_password("wrong", hashed)


def test_hash_is_not_plaintext():
    hashed = hash_password("my-password")
    assert hashed != "my-password"


# ---------------------------------------------------------------------------
# JWT: create and decode
# ---------------------------------------------------------------------------

def test_customer_token_round_trip():
    token = create_token(SUBJECT, "customer", TENANT)
    payload = decode_token(token, "customer")
    assert payload["sub"] == SUBJECT
    assert payload["aud"] == "customer"
    assert payload["tenant"] == TENANT


def test_staff_token_round_trip():
    token = create_token(SUBJECT, "staff", TENANT, extra={"role": "agent"})
    payload = decode_token(token, "staff")
    assert payload["sub"] == SUBJECT
    assert payload["role"] == "agent"


def test_wrong_audience_rejected():
    """Customer token must NOT be accepted as a staff token."""
    token = create_token(SUBJECT, "customer", TENANT)
    with pytest.raises(JWTError):
        decode_token(token, "staff")


def test_staff_token_not_accepted_as_customer():
    token = create_token(SUBJECT, "staff", TENANT)
    with pytest.raises(JWTError):
        decode_token(token, "customer")


def test_tampered_token_rejected():
    token = create_token(SUBJECT, "customer", TENANT)
    tampered = token[:-4] + "XXXX"
    with pytest.raises(JWTError):
        decode_token(tampered, "customer")


def test_token_contains_jti():
    token = create_token(SUBJECT, "customer", TENANT)
    payload = decode_token(token, "customer")
    assert "jti" in payload
    assert len(payload["jti"]) > 0


def test_two_tokens_have_different_jti():
    t1 = create_token(SUBJECT, "customer", TENANT)
    t2 = create_token(SUBJECT, "customer", TENANT)
    p1 = decode_token(t1, "customer")
    p2 = decode_token(t2, "customer")
    assert p1["jti"] != p2["jti"]


# ---------------------------------------------------------------------------
# Cookie kwargs
# ---------------------------------------------------------------------------

def test_cookie_kwargs_httponly():
    kwargs = cookie_kwargs()
    assert kwargs["httponly"] is True


def test_cookie_kwargs_samesite():
    kwargs = cookie_kwargs()
    assert kwargs["samesite"] == "lax"


def test_cookie_names_are_distinct():
    assert CUSTOMER_COOKIE != STAFF_COOKIE

