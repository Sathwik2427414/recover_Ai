"""
P1 test: BusinessClient ToolResult, fingerprint logic, timeout/error handling.
All HTTP calls are mocked with httpx.MockTransport — no real network.
SPEC.md sections 9.5
"""
from __future__ import annotations

import json

import httpx
import pytest

from app.integrations.business_client import BusinessClient, ToolResult, _fingerprint


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_transport(responses: list[httpx.Response]) -> httpx.MockTransport:
    """Return a transport that plays back fixed responses in order."""
    iter_resp = iter(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        return next(iter_resp)

    return httpx.MockTransport(handler)


def _ok(body: dict, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=body)


def _err(status: int) -> httpx.Response:
    return httpx.Response(status, json={"detail": "error"})


# ---------------------------------------------------------------------------
# Fingerprint
# ---------------------------------------------------------------------------

def test_fingerprint_order_changes_on_status():
    fp1 = _fingerprint({"status": "processing", "eta": "2026-01-05", "tracking_id": None})
    fp2 = _fingerprint({"status": "shipped", "eta": "2026-01-05", "tracking_id": "TRK1"})
    assert fp1 != fp2


def test_fingerprint_order_stable():
    fp1 = _fingerprint({"status": "shipped", "eta": "2026-01-05", "tracking_id": "TRK1"})
    fp2 = _fingerprint({"status": "shipped", "eta": "2026-01-05", "tracking_id": "TRK1"})
    assert fp1 == fp2


def test_fingerprint_payment_changes_on_status():
    fp1 = _fingerprint({"status": "pending", "amount": "999.00"})
    fp2 = _fingerprint({"status": "captured", "amount": "999.00"})
    assert fp1 != fp2


def test_fingerprint_is_16_chars():
    fp = _fingerprint({"status": "open"})
    assert len(fp) == 16


# ---------------------------------------------------------------------------
# ToolResult schema
# ---------------------------------------------------------------------------

def test_tool_result_ok():
    r = ToolResult(ok=True, data={"order_id": "ORD-1"}, fingerprint="abcd1234abcd1234")
    assert r.ok is True
    assert r.data["order_id"] == "ORD-1"
    assert r.action_id is not None


def test_tool_result_error():
    r = ToolResult(ok=False, error="Order not found")
    assert r.ok is False
    assert r.error == "Order not found"


# ---------------------------------------------------------------------------
# get_order_status
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_order_status_ok(monkeypatch):
    order_body = {
        "order_id": "ORD-001",
        "status": "shipped",
        "eta": "2026-01-10",
        "tracking_id": "TRK-XYZ",
    }
    transport = _make_transport([_ok(order_body)])

    async def _fake_get(self, path, params=None):
        async with httpx.AsyncClient(transport=transport, timeout=self._timeout) as c:
            return await c.get(f"http://mock{path}", params=params, headers=self._headers)

    monkeypatch.setattr(BusinessClient, "_get", _fake_get)
    client = BusinessClient()
    result = await client.get_order_status("ORD-001", "alice@example.com")
    assert result.ok is True
    assert result.data["order_id"] == "ORD-001"
    assert result.fingerprint is not None
    assert len(result.fingerprint) == 16


@pytest.mark.asyncio
async def test_get_order_status_404(monkeypatch):
    transport = _make_transport([_err(404)])

    async def _fake_get(self, path, params=None):
        async with httpx.AsyncClient(transport=transport, timeout=self._timeout) as c:
            return await c.get(f"http://mock{path}", params=params, headers=self._headers)

    monkeypatch.setattr(BusinessClient, "_get", _fake_get)
    client = BusinessClient()
    result = await client.get_order_status("ORD-999", "alice@example.com")
    assert result.ok is False
    assert "not found" in result.error.lower()


@pytest.mark.asyncio
async def test_get_order_status_timeout(monkeypatch):
    async def _fake_get(self, path, params=None):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(BusinessClient, "_get", _fake_get)
    client = BusinessClient()
    result = await client.get_order_status("ORD-001", "alice@example.com")
    assert result.ok is False
    assert "timeout" in result.error.lower()


# ---------------------------------------------------------------------------
# get_payment_status
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_payment_status_ok(monkeypatch):
    payment_body = {
        "payment_id": "PAY-001",
        "status": "captured",
        "amount": "1999.00",
    }
    transport = _make_transport([_ok(payment_body)])

    async def _fake_get(self, path, params=None):
        async with httpx.AsyncClient(transport=transport, timeout=self._timeout) as c:
            return await c.get(f"http://mock{path}", params=params, headers=self._headers)

    monkeypatch.setattr(BusinessClient, "_get", _fake_get)
    client = BusinessClient()
    result = await client.get_payment_status("alice@example.com", payment_id="PAY-001")
    assert result.ok is True
    assert result.fingerprint is not None


@pytest.mark.asyncio
async def test_get_payment_status_no_ids():
    client = BusinessClient()
    result = await client.get_payment_status("alice@example.com")
    assert result.ok is False
    assert "payment_id or order_id" in result.error


# ---------------------------------------------------------------------------
# create_ticket
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_ticket_ok(monkeypatch):
    ticket_create_body = {"ticket_id": "TCK-000001"}
    ticket_read_body = {
        "ticket_id": "TCK-000001",
        "subject": "Order issue",
        "status": "open",
    }
    post_transport = _make_transport([_ok(ticket_create_body, 201)])
    get_transport = _make_transport([_ok(ticket_read_body)])

    async def _fake_post(self, path, body, idempotency_key):
        async with httpx.AsyncClient(transport=post_transport, timeout=self._timeout) as c:
            return await c.post(f"http://mock{path}", json=body)

    async def _fake_get(self, path, params=None):
        async with httpx.AsyncClient(transport=get_transport, timeout=self._timeout) as c:
            return await c.get(f"http://mock{path}", params=params)

    monkeypatch.setattr(BusinessClient, "_post", _fake_post)
    monkeypatch.setattr(BusinessClient, "_get", _fake_get)

    client = BusinessClient()
    result = await client.create_ticket(
        customer_email="alice@example.com",
        subject="Order issue",
        category="shipping",
        priority="normal",
        body="My order is late",
        linked_order_id="ORD-001",
        idempotency_key="idem-001",
    )
    assert result.ok is True
    assert result.data["ticket_id"] == "TCK-000001"


@pytest.mark.asyncio
async def test_create_ticket_503(monkeypatch):
    async def _fake_post(self, path, body, idempotency_key):
        return httpx.Response(503, json={"detail": "unavailable"})

    monkeypatch.setattr(BusinessClient, "_post", _fake_post)
    client = BusinessClient()
    result = await client.create_ticket(
        customer_email="alice@example.com",
        subject="Test",
        category="general",
        priority="normal",
        body="help",
        linked_order_id=None,
        idempotency_key="idem-002",
    )
    assert result.ok is False
    assert "unavailable" in result.error.lower()

