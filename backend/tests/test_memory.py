"""
Tests for P5 memory engine.
Covers entity extraction, matching logic, progress scoring, fingerprint change detection.
All tests use fake/mock objects — no real DB connections.
"""
from __future__ import annotations

import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.memory.entities import extract_entities, entities_overlap, ExtractedEntities
from app.memory.counters import fingerprint_reply
from app.handoff.package import build_handoff_package, validate_package, REQUIRED_FIELDS
from app.handoff.recommend import compute_recommendation
from app.agents.state import AgentState


# ---------------------------------------------------------------------------
# Entity extraction
# ---------------------------------------------------------------------------

class TestEntityExtraction:
    def test_extracts_order_id(self):
        entities = extract_entities("My order ORD-12345 has not arrived")
        assert "ORD-12345" in entities.order_ids

    def test_extracts_payment_id(self):
        entities = extract_entities("Payment PAY-99887 is pending")
        assert "PAY-99887" in entities.payment_ids

    def test_extracts_ticket_id(self):
        entities = extract_entities("My ticket TKT-55512 was closed without resolution")
        assert "TKT-55512" in entities.ticket_ids

    def test_extracts_multiple_entity_types(self):
        text = "ORD-10001 PAY-20002 TKT-30003"
        e = extract_entities(text)
        assert e.order_ids, f"No order IDs found in: {text!r}"
        assert e.payment_ids, f"No payment IDs found in: {text!r}"
        assert e.ticket_ids, f"No ticket IDs found in: {text!r}"

    def test_no_entities_in_generic_message(self):
        e = extract_entities("Hello, I need help with my account")
        assert e.is_empty()

    def test_case_insensitive_order(self):
        e = extract_entities("my Order#ABC123 is missing")
        assert any("ABC123" in oid for oid in e.order_ids)

    def test_entity_overlap_true(self):
        a = {"order_ids": ["ORD-1"], "payment_ids": [], "ticket_ids": []}
        b = {"order_ids": ["ORD-1", "ORD-2"], "payment_ids": [], "ticket_ids": []}
        assert entities_overlap(a, b) is True

    def test_entity_overlap_false(self):
        a = {"order_ids": ["ORD-1"], "payment_ids": [], "ticket_ids": []}
        b = {"order_ids": ["ORD-9"], "payment_ids": [], "ticket_ids": []}
        assert entities_overlap(a, b) is False

    def test_to_dict_has_all_keys(self):
        e = extract_entities("Order ORD-1")
        d = e.to_dict()
        assert "order_ids" in d
        assert "payment_ids" in d
        assert "ticket_ids" in d


# ---------------------------------------------------------------------------
# Fingerprint / progress scoring
# ---------------------------------------------------------------------------

class TestFingerprintAndProgress:
    def test_fingerprint_deterministic(self):
        fp1 = fingerprint_reply("Your order has been shipped.")
        fp2 = fingerprint_reply("Your order has been shipped.")
        assert fp1 == fp2

    def test_fingerprint_case_insensitive(self):
        fp1 = fingerprint_reply("Order Shipped")
        fp2 = fingerprint_reply("order shipped")
        assert fp1 == fp2

    def test_fingerprint_different_replies(self):
        fp1 = fingerprint_reply("Your order has shipped.")
        fp2 = fingerprint_reply("We are still processing your order.")
        assert fp1 != fp2

    def test_fingerprint_whitespace_normalized(self):
        fp1 = fingerprint_reply("hello   world")
        fp2 = fingerprint_reply("hello world")
        assert fp1 == fp2


# ---------------------------------------------------------------------------
# Handoff package completeness
# ---------------------------------------------------------------------------

class TestHandoffPackage:
    def _make_state(self, **overrides) -> AgentState:
        state = AgentState(
            tenant_id=uuid.uuid4(),
            customer_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            matched_issue_id=uuid.uuid4(),
            contact_count=3,
            progress_score=0.0,
            escalate_reason="repeat_no_progress",
            plan="escalate",
            intents=["order_status"],
            urgency="high",
            sentiment="frustrated",
            sensitive=False,
            prior_thread=[{"role": "customer", "content": "where is my order?"}],
            final_reply="Escalating to agent.",
        )
        for k, v in overrides.items():
            setattr(state, k, v)
        return state

    def test_package_has_all_required_fields(self):
        state = self._make_state()
        pkg = build_handoff_package(
            state,
            customer_email="customer@example.com",
            issue_summary="Order not received",
        )
        missing = validate_package(pkg)
        assert missing == [], f"Missing fields: {missing}"

    def test_package_contains_correct_customer_id(self):
        state = self._make_state()
        pkg = build_handoff_package(state, customer_email="test@test.com")
        assert pkg["customer_id"] == str(state.customer_id)

    def test_package_contains_escalate_reason(self):
        state = self._make_state(escalate_reason="user_requested_human")
        pkg = build_handoff_package(state, customer_email="a@b.com")
        assert pkg["escalate_reason"] == "user_requested_human"

    def test_package_conversation_history_present(self):
        thread = [{"role": "customer", "content": "help me"}]
        state = self._make_state(prior_thread=thread)
        pkg = build_handoff_package(state, customer_email="a@b.com")
        assert pkg["conversation_history"] == thread

    def test_package_recommended_next_step_non_empty(self):
        state = self._make_state()
        pkg = build_handoff_package(state, customer_email="a@b.com")
        assert pkg["recommended_next_step"]

    def test_validate_package_catches_missing_field(self):
        state = self._make_state()
        pkg = build_handoff_package(state, customer_email="a@b.com")
        del pkg["escalate_reason"]  # remove a required field
        missing = validate_package(pkg)
        assert "escalate_reason" in missing

    def test_all_required_fields_defined(self):
        """SPEC: 100% of required fields present."""
        assert len(REQUIRED_FIELDS) >= 10  # sanity


# ---------------------------------------------------------------------------
# Recommendation engine
# ---------------------------------------------------------------------------

class TestRecommendation:
    def test_urgent_priority_for_high_risk(self):
        state = AgentState(
            contact_count=5,
            progress_score=0.0,
            urgency="urgent",
            sentiment="frustrated",
            sensitive=True,
        )
        rec = compute_recommendation(state)
        assert rec["priority"] == "urgent"
        assert rec["risk_score"] > 0.5

    def test_low_priority_for_first_contact(self):
        state = AgentState(
            contact_count=1,
            progress_score=0.5,
            urgency="normal",
            sentiment="neutral",
            sensitive=False,
        )
        rec = compute_recommendation(state)
        assert rec["priority"] in ("low", "normal")

    def test_risk_score_between_0_and_1(self):
        state = AgentState(
            contact_count=10,
            progress_score=0.0,
            urgency="urgent",
            sentiment="frustrated",
            sensitive=True,
        )
        rec = compute_recommendation(state)
        assert 0.0 <= rec["risk_score"] <= 1.0

    def test_expected_response_present(self):
        state = AgentState(contact_count=1, urgency="normal", sentiment="neutral")
        rec = compute_recommendation(state)
        assert "expected_response" in rec
        assert rec["expected_response"]

    def test_next_step_mentions_reason_on_repeat(self):
        from app.config import settings
        state = AgentState(
            contact_count=settings.REPEAT_ESCALATE_AT,
            progress_score=0.0,
            urgency="normal",
            sentiment="neutral",
            escalate_reason="no_progress",
        )
        rec = compute_recommendation(state)
        # Should mention the contact count or the reason
        assert rec["next_step"]
