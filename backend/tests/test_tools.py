"""
P9 tests: new agent tools (refund, tracking, cancel, address), per-claim guard
evidence, and seed-data referential integrity.
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agents.action import ActionPlan
from app.agents.state import AgentState
from app.core.llm import DemoLLMClient
from app.guards.output_guard import run_output_guard
from app.guards.templates import ACTION_CLAIM_FAILED_TEMPLATE
from app.integrations.business_client import ToolResult
from app.mock_business.service import MockBusinessService
from app.errors import AppValidationError

SEED_DIR = Path(__file__).parent.parent.parent / "seed"


def _plan(message: str) -> ActionPlan:
    user = f"Customer intents: other\nMessage: {message!r}\nUrgency: normal"
    return asyncio.run(DemoLLMClient().complete(system="", user=user, schema=ActionPlan))


def _state(draft: str, results: list[ToolResult]) -> AgentState:
    return AgentState(
        tenant_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        message_id=uuid.uuid4(),
        draft_reply=draft,
        tool_results=results,
    )


# ---------------------------------------------------------------------------
# Demo planner
# ---------------------------------------------------------------------------

def test_demo_planner_cancel():
    plan = _plan("Please cancel my order ORD-20020.")
    assert plan.tool == "cancel_order"
    assert plan.order_id == "ORD-20020"


def test_demo_planner_address_change():
    plan = _plan("Change the shipping address for ORD-20020 to 5 MG Road, Bengaluru, 560001.")
    assert plan.tool == "update_shipping_address"
    assert plan.address_postal_code == "560001"
    assert plan.address_city == "Bengaluru"


def test_demo_planner_refund_status():
    plan = _plan("What is the status of my refund RFD-1008 for ORD-20004?")
    assert plan.tool == "get_refund_status"
    assert plan.refund_id == "RFD-1008"


def test_demo_planner_tracking():
    plan = _plan("Where is my package for ORD-20008?")
    assert plan.tool == "get_shipment_tracking"
    assert plan.order_id == "ORD-20008"


def test_demo_planner_create_refund():
    plan = _plan("I want a refund for ORD-20021 because it is damaged.")
    assert plan.tool == "create_refund"
    assert plan.order_id == "ORD-20021"


# ---------------------------------------------------------------------------
# Output guard: per-claim evidence
# ---------------------------------------------------------------------------

def test_guard_blocks_refund_claim_without_refund_tool():
    state = _state(
        "Refund RFD-1008 is currently 'processing'.",
        [ToolResult(ok=True, tool_name="get_order_status", data={"items": []})],
    )
    result = run_output_guard(state)
    assert not result.guard_passed
    assert result.final_reply == ACTION_CLAIM_FAILED_TEMPLATE


def test_guard_allows_refund_claim_with_refund_tool():
    state = _state(
        "Refund RFD-1008 is currently 'processing'.",
        [ToolResult(ok=True, tool_name="get_refund_status", data={"refund_id": "RFD-1008"})],
    )
    assert run_output_guard(state).guard_passed


def test_guard_blocks_cancel_claim_without_cancel_tool():
    state = _state(
        "Order ORD-20020 has been cancelled.",
        [ToolResult(ok=True, tool_name="get_order_status", data={"items": []})],
    )
    assert not run_output_guard(state).guard_passed


def test_guard_allows_cancel_claim_with_cancel_tool():
    state = _state(
        "Order ORD-20020 has been cancelled.",
        [ToolResult(ok=True, tool_name="cancel_order", data={"cancelled": True})],
    )
    assert run_output_guard(state).guard_passed


def test_guard_blocks_address_claim_without_address_tool():
    state = _state(
        "Your address has been updated.",
        [ToolResult(ok=True, tool_name="get_order_status", data={"items": []})],
    )
    assert not run_output_guard(state).guard_passed


def test_guard_allows_address_claim_with_address_tool():
    state = _state(
        "Your address has been updated.",
        [ToolResult(ok=True, tool_name="update_shipping_address", data={"address_updated": True})],
    )
    assert run_output_guard(state).guard_passed


def test_guard_infers_tool_from_data_when_name_missing():
    state = _state(
        "Refund RFD-1008 is currently 'processing'.",
        [ToolResult(ok=True, data={"refund_id": "RFD-1008", "status": "processing"})],
    )
    assert run_output_guard(state).guard_passed


# ---------------------------------------------------------------------------
# Service behavior (demo store, no DB)
# ---------------------------------------------------------------------------

@pytest.fixture
def demo_db(monkeypatch):
    monkeypatch.setattr("app.db.session.is_real_session_down", lambda session: True)


def test_create_refund_above_cap_requires_approval(demo_db):
    svc = MockBusinessService(AsyncMock())
    result = asyncio.run(
        svc.create_refund("alice@example.com", "ORD-20021", "Damaged on arrival", "test-refund-1")
    )
    assert result["status"] == "requested"
    assert result["requires_approval"] is True
    assert result["amount"] == 18999


def test_create_refund_rejects_unshipped_order(demo_db):
    svc = MockBusinessService(AsyncMock())
    with pytest.raises(AppValidationError):
        asyncio.run(
            svc.create_refund("alice@example.com", "ORD-20001", "Changed mind", "test-refund-2")
        )


def test_cancel_order_in_window(demo_db):
    svc = MockBusinessService(AsyncMock())
    result = asyncio.run(
        svc.cancel_order("alice@example.com", "ORD-20020", "Ordered by mistake", "test-cancel-1")
    )
    assert result["cancelled"] is True
    assert result["status"] == "cancelled"


def test_update_address_in_window(demo_db):
    svc = MockBusinessService(AsyncMock())
    address = {
        "line1": "5 MG Road",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560001",
        "country": "IN",
    }
    result = asyncio.run(
        svc.update_shipping_address("gaurav@example.com", "ORD-20016", address, "test-address-1")
    )
    assert result["address_updated"] is True
    assert result["shipping_address"]["postal_code"] == "560001"


# ---------------------------------------------------------------------------
# Seed data integrity
# ---------------------------------------------------------------------------

def _load(name: str) -> list[dict]:
    return json.loads((SEED_DIR / name).read_text(encoding="utf-8"))


def test_seed_orders_payments_refunds_are_referential():
    orders = {o["order_id"]: o for o in _load("orders.json")}
    payments = {p["payment_id"]: p for p in _load("payments.json")}
    tickets = _load("tickets.json")

    for p in payments.values():
        assert p["order_id"] in orders, p["payment_id"]
        assert orders[p["order_id"]]["customer_email"] == p["customer_email"]

    for r in _load("refunds.json"):
        assert r["order_id"] in orders, r["refund_id"]
        assert r["payment_id"] in payments, r["refund_id"]
        assert payments[r["payment_id"]]["order_id"] == r["order_id"]
        assert r["amount"] <= orders[r["order_id"]]["total"]

    for t in tickets:
        if t.get("linked_order_id"):
            assert t["linked_order_id"] in orders, t["ticket_id"]


def test_seed_order_ids_unique_and_totals_consistent():
    orders = _load("orders.json")
    assert len(orders) >= 20
    assert len({o["order_id"] for o in orders}) == len(orders)
    for o in orders:
        expected = sum(item["price"] * item["qty"] for item in o["items"])
        assert o["total"] == expected, o["order_id"]


def test_scenarios_reference_existing_ids():
    orders = {o["order_id"] for o in _load("orders.json")}
    payments = {p["payment_id"] for p in _load("payments.json")}
    refunds = {r["refund_id"] for r in _load("refunds.json")}

    text = (SEED_DIR / "scenarios.yaml").read_text(encoding="utf-8")
    for oid in re.findall(r"\bORD-\d{6}\b", text):
        assert oid in orders, oid
    for pid in re.findall(r"\bPAY-\d{4,}\b", text):
        assert pid in payments, pid
    for rid in re.findall(r"\bRFD-\d{4,}\b", text):
        assert rid in refunds, rid
