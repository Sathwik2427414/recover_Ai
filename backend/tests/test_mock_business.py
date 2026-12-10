"""
P1 test: mock business API endpoints, idempotency, cross-customer 404,
failure injection.  Uses httpx.AsyncClient against the real FastAPI app
with an in-memory SQLite-compatible fake — but since we need mock_biz schema
and PostgreSQL-only features, we mock the service directly.

SPEC.md sections 8.5, 9.5
"""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.mock_business.service import MockBusinessService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MOCK_HEADERS = {
    "X-Business-Key": "dev-business-key",
    "X-Requested-With": "resolveai",
}

IDEMPOTENCY = {"Idempotency-Key": "idem-001"}


def _order_data() -> dict:
    return {
        "order_id": "ORD-001",
        "customer_email": "alice@example.com",
        "status": "shipped",
        "items": [{"sku": "PROD-1", "qty": 1}],
        "total": 1999.0,
        "placed_at": "2026-01-01T00:00:00Z",
        "eta": "2026-01-05",
        "carrier": "FedEx",
        "tracking_id": "TRK-XYZ",
        "fingerprint": "aabbccdd11223344",
    }


def _payment_data() -> dict:
    return {
        "payment_id": "PAY-001",
        "order_id": "ORD-001",
        "customer_email": "alice@example.com",
        "amount": 1999.0,
        "status": "captured",
        "updated_at": "2026-01-01T00:00:00Z",
        "fingerprint": "11223344aabbccdd",
    }


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_failures():
    """Clear any injected failures between tests."""
    MockBusinessService._failures.clear()
    yield
    MockBusinessService._failures.clear()


@pytest.fixture
def mock_get_order(monkeypatch):
    async def _fake(self, order_id, email):
        if email != "alice@example.com":
            return None
        if order_id != "ORD-001":
            return None
        return _order_data()
    monkeypatch.setattr(MockBusinessService, "get_order", _fake)


@pytest.fixture
def mock_get_payment(monkeypatch):
    async def _fake(self, payment_id, email):
        if email != "alice@example.com":
            return None
        if payment_id != "PAY-001":
            return None
        return _payment_data()
    monkeypatch.setattr(MockBusinessService, "get_payment", _fake)


@pytest.fixture
def mock_get_payment_by_order(monkeypatch):
    async def _fake(self, order_id, email):
        if email != "alice@example.com":
            return None
        if order_id != "ORD-001":
            return None
        return _payment_data()
    monkeypatch.setattr(MockBusinessService, "get_payment_by_order", _fake)


@pytest.fixture
def mock_create_ticket(monkeypatch):
    async def _fake(self, email, subject, category, priority, body, linked_order_id, idempotency_key):
        return {
            "ticket_id": "TCK-000001",
            "subject": subject,
            "category": category,
            "priority": priority,
            "status": "open",
            "created_at": "2026-01-01T00:00:00Z",
        }
    monkeypatch.setattr(MockBusinessService, "create_ticket", _fake)


@pytest.fixture
def mock_get_ticket(monkeypatch):
    async def _fake(self, ticket_id):
        if ticket_id == "TCK-000001":
            return {"ticket_id": ticket_id, "subject": "Test", "status": "open"}
        return None
    monkeypatch.setattr(MockBusinessService, "get_ticket", _fake)


# ---------------------------------------------------------------------------
# Tests: orders
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_order_success(mock_get_order):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/orders/ORD-001",
            params={"email": "alice@example.com"},
            headers=MOCK_HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["order_id"] == "ORD-001"
    assert body["status"] == "shipped"
    assert "fingerprint" in body


@pytest.mark.asyncio
async def test_get_order_cross_customer_404(mock_get_order):
    """Email mismatch must return 404 — cross-customer isolation."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/orders/ORD-001",
            params={"email": "eve@evil.com"},
            headers=MOCK_HEADERS,
        )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_order_missing_key():
    """Missing API key must return 422 (header required)."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/orders/ORD-001",
            params={"email": "alice@example.com"},
        )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_get_order_wrong_key():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/orders/ORD-001",
            params={"email": "alice@example.com"},
            headers={"X-Business-Key": "wrong"},
        )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Tests: failure injection
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_failure_injection_order(mock_get_order):
    """Injecting 1 failure makes the first request 503."""
    MockBusinessService.inject_failure("get_order_status", 1)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/orders/ORD-001",
            params={"email": "alice@example.com"},
            headers=MOCK_HEADERS,
        )
        assert resp.status_code == 503
        # Second request succeeds (counter exhausted)
        resp2 = await client.get(
            "/mock/v1/orders/ORD-001",
            params={"email": "alice@example.com"},
            headers=MOCK_HEADERS,
        )
        assert resp2.status_code == 200


# ---------------------------------------------------------------------------
# Tests: payments
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_payment_success(mock_get_payment):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/payments/PAY-001",
            params={"email": "alice@example.com"},
            headers=MOCK_HEADERS,
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["payment_id"] == "PAY-001"
    assert "fingerprint" in body


@pytest.mark.asyncio
async def test_get_payment_cross_customer_404(mock_get_payment):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/mock/v1/payments/PAY-001",
            params={"email": "eve@evil.com"},
            headers=MOCK_HEADERS,
        )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests: tickets
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_ticket_success(mock_create_ticket, mock_get_ticket):
    payload = {
        "email": "alice@example.com",
        "subject": "Order delay",
        "category": "shipping",
        "priority": "normal",
        "body": "My order is late.",
        "linked_order_id": "ORD-001",
    }
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/mock/v1/tickets",
            json=payload,
            headers={**MOCK_HEADERS, **IDEMPOTENCY},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticket_id"] == "TCK-000001"


@pytest.mark.asyncio
async def test_create_ticket_missing_idempotency_key(mock_create_ticket):
    """Missing Idempotency-Key must return 422."""
    payload = {
        "email": "alice@example.com",
        "subject": "Test",
        "category": "general",
        "priority": "normal",
        "body": "help",
    }
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/mock/v1/tickets",
            json=payload,
            headers=MOCK_HEADERS,  # no Idempotency-Key
        )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Tests: admin endpoints (DEMO_MODE gating)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_admin_advance_blocked_without_demo_mode(monkeypatch):
    monkeypatch.setattr("app.config.settings.DEMO_MODE", False)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/mock/admin/advance",
            json={"entity_type": "order", "entity_id": "ORD-001", "new_status": "delivered"},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_admin_fail_blocked_without_demo_mode(monkeypatch):
    monkeypatch.setattr("app.config.settings.DEMO_MODE", False)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/mock/admin/fail",
            json={"tool": "get_order_status", "count": 3},
        )
    assert resp.status_code == 403
