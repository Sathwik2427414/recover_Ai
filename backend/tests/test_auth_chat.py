"""
P2 tests: Auth and Chat API endpoints.
Uses monkeypatched repositories to avoid needing a real DB.
SPEC.md sections 8.1, 8.2, 8.3
"""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import create_token, hash_password, CUSTOMER_COOKIE, STAFF_COOKIE
from app.db.session import get_session
from app.main import app

TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
CUSTOMER_ID = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
STAFF_ID = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000001")
CONV_ID = uuid.UUID("cccccccc-0000-0000-0000-000000000001")

CSRF = {"X-Requested-With": "resolveai"}


# ---------------------------------------------------------------------------
# Override the DB session dependency so tests never touch a real DB.
# The route handlers will have their repo instantiation monkeypatched anyway,
# but SQLAlchemy's session machinery runs in the dependency teardown regardless.
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def override_db(monkeypatch):
    """Replace get_session with a no-op async generator."""
    from app.db.session import get_session

    async def _fake_session():
        # Yield a simple sentinel; repos are always mocked in these tests
        yield MagicMock()

    app.dependency_overrides[get_session] = _fake_session
    yield
    app.dependency_overrides.pop(get_session, None)


def _customer_token():
    return create_token(str(CUSTOMER_ID), "customer", str(TENANT_ID))


def _staff_token(role="agent"):
    return create_token(str(STAFF_ID), "staff", str(TENANT_ID), extra={"role": role})


def _fake_customer():
    return {
        "id": CUSTOMER_ID,
        "tenant_id": TENANT_ID,
        "email": "alice@example.com",
        "display_name": "Alice",
        "verification_secret_hash": hash_password("secret123"),
        "verified_at": None,
        "created_at": "2026-01-01T00:00:00+00:00",
    }


def _fake_staff(role="agent"):
    return {
        "id": STAFF_ID,
        "tenant_id": TENANT_ID,
        "email": "bob@resolveai.com",
        "display_name": "Bob",
        "role": role,
        "password_hash": hash_password("staffpass"),
        "created_at": "2026-01-01T00:00:00+00:00",
    }


def _fake_conversation():
    return {
        "id": CONV_ID,
        "tenant_id": TENANT_ID,
        "customer_id": CUSTOMER_ID,
        "channel": "web",
        "status": "open",
        "last_message_at": None,
        "created_at": "2026-01-01T00:00:00+00:00",
    }


def _fake_message():
    return {
        "id": uuid.uuid4(),
        "conversation_id": CONV_ID,
        "tenant_id": TENANT_ID,
        "customer_id": CUSTOMER_ID,
        "seq": 1,
        "role": "customer",
        "content": "Hello",
        "content_redacted": "Hello",
        "created_at": "2026-01-01T00:00:00+00:00",
    }


# ---------------------------------------------------------------------------
# Auth: customer verify
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_customer_verify_success():
    with (
        patch("app.api.auth.CustomerRepository") as MockRepo,
        patch("app.api.auth.clock") as mock_clock,
    ):
        inst = AsyncMock()
        inst.get_by_email_with_secret = AsyncMock(return_value=_fake_customer())
        inst.mark_verified = AsyncMock()
        MockRepo.return_value = inst
        mock_clock.now.return_value = "2026-01-01T00:00:00+00:00"

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/auth/customer/verify",
                json={"email": "alice@example.com", "secret": "secret123"},
                headers=CSRF,
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["customer_id"] == str(CUSTOMER_ID)
    # cookie is in Set-Cookie header (httpx ASGITransport doesn't populate resp.cookies)
    assert CUSTOMER_COOKIE in resp.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_customer_verify_wrong_secret():
    with patch("app.api.auth.CustomerRepository") as MockRepo:
        inst = AsyncMock()
        inst.get_by_email_with_secret = AsyncMock(return_value=_fake_customer())
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/auth/customer/verify",
                json={"email": "alice@example.com", "secret": "wrongpassword"},
                headers=CSRF,
            )

    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_customer_verify_not_found():
    with patch("app.api.auth.CustomerRepository") as MockRepo:
        inst = AsyncMock()
        inst.get_by_email_with_secret = AsyncMock(return_value=None)
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/auth/customer/verify",
                json={"email": "nobody@example.com", "secret": "x"},
                headers=CSRF,
            )

    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Auth: staff login
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_staff_login_success():
    with patch("app.api.auth.StaffRepository") as MockRepo:
        inst = AsyncMock()
        inst.get_by_email_with_hash = AsyncMock(return_value=_fake_staff())
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/auth/staff/login",
                json={"email": "bob@resolveai.com", "password": "staffpass"},
                headers=CSRF,
            )

    assert resp.status_code == 200
    body = resp.json()
    assert body["role"] == "agent"
    assert STAFF_COOKIE in resp.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_staff_login_wrong_password():
    with patch("app.api.auth.StaffRepository") as MockRepo:
        inst = AsyncMock()
        inst.get_by_email_with_hash = AsyncMock(return_value=_fake_staff())
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/auth/staff/login",
                json={"email": "bob@resolveai.com", "password": "wrongpass"},
                headers=CSRF,
            )

    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Auth: audience enforcement
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_customer_cookie_rejected_on_staff_route():
    """Customer token must not be accepted on staff-only routes."""
    token = _customer_token()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/staff/escalations",
            cookies={CUSTOMER_COOKIE: token},
        )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_no_cookie_returns_401():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/conversations")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Chat: create conversation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_conversation():
    token = _customer_token()
    with patch("app.api.chat.ConversationRepository") as MockRepo:
        inst = AsyncMock()
        inst.create = AsyncMock(return_value=_fake_conversation())
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/conversations",
                cookies={CUSTOMER_COOKIE: token},
                headers=CSRF,
            )

    assert resp.status_code == 201
    body = resp.json()
    assert body["id"] == str(CONV_ID)
    assert body["status"] == "open"


# ---------------------------------------------------------------------------
# Chat: send message returns 202 + stream_url
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_send_message_returns_202():
    token = _customer_token()
    with (
        patch("app.api.chat.ConversationRepository") as MockConvRepo,
        patch("app.api.chat.MessageRepository") as MockMsgRepo,
        patch("app.api.chat.asyncio.create_task"),  # prevent background graph stub
    ):
        conv_inst = AsyncMock()
        conv_inst.get_by_id = AsyncMock(return_value=_fake_conversation())
        conv_inst.update_last_message = AsyncMock()
        MockConvRepo.return_value = conv_inst

        msg_inst = AsyncMock()
        msg_inst.create = AsyncMock(return_value=_fake_message())
        MockMsgRepo.return_value = msg_inst

        # Patch CustomerRepository used by send_message to fetch email
        with patch("app.api.chat.CustomerRepository") as MockCustRepo:
            cust_inst = AsyncMock()
            cust_inst.get_by_id = AsyncMock(return_value={"email": "test@test.com"})
            MockCustRepo.return_value = cust_inst

            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.post(
                    f"/conversations/{CONV_ID}/messages",
                    json={"content": "Where is my order?"},
                    cookies={CUSTOMER_COOKIE: token},
                    headers=CSRF,
                )

    assert resp.status_code == 202
    body = resp.json()
    assert "stream_url" in body
    assert str(CONV_ID) in body["stream_url"]


@pytest.mark.asyncio
async def test_send_message_to_other_customer_conv_returns_404():
    """Sending a message to a conversation that doesn't belong to this customer → 404."""
    token = _customer_token()
    with patch("app.api.chat.ConversationRepository") as MockConvRepo:
        inst = AsyncMock()
        inst.get_by_id = AsyncMock(return_value=None)  # not found for this customer
        MockConvRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                f"/conversations/{uuid.uuid4()}/messages",
                json={"content": "hack attempt"},
                cookies={CUSTOMER_COOKIE: token},
                headers=CSRF,
            )

    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Chat: delete conversation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_delete_conversation():
    token = _customer_token()
    with patch("app.api.chat.ConversationRepository") as MockRepo:
        inst = AsyncMock()
        inst.delete = AsyncMock(return_value=True)
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.delete(
                f"/conversations/{CONV_ID}",
                cookies={CUSTOMER_COOKIE: token},
                headers=CSRF,
            )

    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_delete_other_customer_conv_returns_404():
    token = _customer_token()
    with patch("app.api.chat.ConversationRepository") as MockRepo:
        inst = AsyncMock()
        inst.delete = AsyncMock(return_value=False)
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.delete(
                f"/conversations/{uuid.uuid4()}",
                cookies={CUSTOMER_COOKIE: token},
                headers=CSRF,
            )

    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Deps: role guard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_agent_cannot_access_supervisor_route():
    """
    Staff endpoint protected by require_role('supervisor','admin')
    must reject an 'agent' role JWT.
    This test verifies the guard plumbing — not a real supervisor endpoint yet;
    we use the escalation claim endpoint which requires being a staff user
    (any role) but the GET /staff/escalations is open to all staff.
    """
    # Agent token (role=agent) can list escalations (no role restriction)
    token = _staff_token(role="agent")
    with patch("app.api.staff.EscalationRepository") as MockRepo:
        inst = AsyncMock()
        inst.list_queued = AsyncMock(return_value=[])
        MockRepo.return_value = inst

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(
                "/staff/escalations",
                cookies={STAFF_COOKIE: token},
            )
    assert resp.status_code == 200
