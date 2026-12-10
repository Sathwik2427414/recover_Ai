"""
Tests for P5 handoff and escalation queue.
Covers package completeness (SPEC: 100% required fields) and escalation creation.
Uses mocked DB session — no real DB.
"""
from __future__ import annotations

import uuid
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.agents.state import AgentState
from app.handoff.package import build_handoff_package, validate_package, REQUIRED_FIELDS
from app.handoff.recommend import compute_recommendation


class TestHandoffCompleteness:
    """SPEC acceptance: handoff package completeness = 100%."""

    def _full_state(self) -> AgentState:
        return AgentState(
            tenant_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
            customer_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            matched_issue_id=uuid.uuid4(),
            contact_count=4,
            progress_score=0.0,
            escalate_reason="repeat_no_progress",
            plan="escalate",
            intents=["order_status"],
            urgency="high",
            sentiment="frustrated",
            sensitive=False,
            prior_thread=[
                {"role": "customer", "content": "Where is my order?"},
                {"role": "assistant", "content": "Let me check that for you."},
                {"role": "customer", "content": "Still not resolved!"},
            ],
            final_reply="I am escalating your case to a human agent.",
        )

    def test_all_required_fields_present(self):
        state = self._full_state()
        pkg = build_handoff_package(
            state,
            customer_email="customer@shop.example",
            issue_summary="Order ORD-9876 not delivered after 7 days",
        )
        missing = validate_package(pkg)
        assert missing == [], f"Missing required fields: {missing}"

    def test_field_types_correct(self):
        state = self._full_state()
        pkg = build_handoff_package(state, customer_email="a@b.com")
        assert isinstance(pkg["customer_id"], str)
        assert isinstance(pkg["contact_count"], int)
        assert isinstance(pkg["progress_score"], float)
        assert isinstance(pkg["conversation_history"], list)
        assert isinstance(pkg["risk_score"], float)
        assert isinstance(pkg["handoff_at"], str)

    def test_conversation_history_matches_prior_thread(self):
        state = self._full_state()
        pkg = build_handoff_package(state, customer_email="x@y.com")
        assert len(pkg["conversation_history"]) == len(state.prior_thread)

    def test_package_serialisable_to_json(self):
        """Package must be JSON-serialisable for DB storage."""
        state = self._full_state()
        pkg = build_handoff_package(state, customer_email="x@y.com")
        # Should not raise
        dumped = json.dumps(pkg, default=str)
        loaded = json.loads(dumped)
        assert loaded["customer_id"] == str(state.customer_id)

    def test_required_fields_set_covers_spec(self):
        """Ensure REQUIRED_FIELDS matches spec list."""
        expected = {
            "customer_id", "customer_email", "issue_id", "issue_summary",
            "contact_count", "progress_score", "escalate_reason",
            "conversation_history", "recommended_next_step",
            "priority", "risk_score", "handoff_at",
        }
        assert expected == REQUIRED_FIELDS


class TestEscalationQueue:
    """Tests for enqueue_escalation with mocked DB."""

    async def test_enqueue_creates_db_row(self):
        from app.handoff.queue import enqueue_escalation

        state = AgentState(
            tenant_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
            customer_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            matched_issue_id=uuid.uuid4(),
            escalate_reason="user_requested_human",
            plan="escalate",
        )
        pkg = build_handoff_package(state, customer_email="user@shop.com")

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()

        with patch("app.core.sse.event_bus.publish", new=AsyncMock()):
            esc_id = await enqueue_escalation(
                state, pkg,
                session=mock_session,
                tenant_id=state.tenant_id,
            )

        assert isinstance(esc_id, uuid.UUID)
        assert mock_session.execute.called
        assert mock_session.commit.called

    async def test_enqueue_publishes_sse_event(self):
        from app.handoff.queue import enqueue_escalation

        state = AgentState(
            tenant_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
            customer_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            escalate_reason="sensitive_topic",
            plan="escalate",
        )
        pkg = build_handoff_package(state, customer_email="a@b.com")

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.commit = AsyncMock()

        published = []
        async def _capture_publish(channel, event):
            published.append((channel, event))

        with patch("app.handoff.queue.event_bus") as mock_bus:
            mock_bus.publish = _capture_publish
            await enqueue_escalation(
                state, pkg,
                session=mock_session,
                tenant_id=state.tenant_id,
            )

        assert len(published) == 1
        channel, event = published[0]
        assert "escalation" in channel or "staff" in channel
        assert event["type"] == "escalation"
        assert event["reason"] == "sensitive_topic"

