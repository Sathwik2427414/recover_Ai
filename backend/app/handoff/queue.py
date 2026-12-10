"""
Escalation queue - SPEC.md section 12.
Creates an escalation row in the database and fires an SSE event to the
staff console channel.
"""
from __future__ import annotations

import uuid
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.core import clock
from app.core.sse import event_bus

# SSE channel key for staff console
STAFF_CHANNEL = "staff:escalations"

# In-memory demo escalation store (used when Postgres is unavailable in DEMO_MODE)
_DEMO_ESCALATIONS: list[dict[str, Any]] = [
    {
        "id": "20000000-0000-0000-0000-000000000001",
        "customer_id": "aaaaaaaa-0000-0000-0000-000000000001",
        "issue_id": "30000000-0000-0000-0000-000000000001",
        "reason": "Customer requested human supervisor after repeated contact",
        "status": "queued",
        "priority": "high",
        "queued_at": "2026-11-23T12:00:00Z",
        "created_at": "2026-11-23T12:00:00Z",
        "handoff_package": {
            "customer_id": "aaaaaaaa-0000-0000-0000-000000000001",
            "customer_email": "alice@example.com",
            "conversation_id": "20000000-0000-0000-0000-000000000099",
            "issue_id": "30000000-0000-0000-0000-000000000001",
            "issue_summary": "Delayed refund for order ORD-20002",
            "contact_count": 3,
            "progress_score": 0.25,
            "escalate_reason": "Customer expressed repeated frustration regarding delayed refund",
            "conversation_history": [
                {"role": "customer", "content": "Where is my refund for ORD-20002?"},
                {"role": "assistant", "content": "I see your return was received. The refund is processing with the bank."},
                {"role": "customer", "content": "It has been 10 days! Can I speak to a human supervisor?"},
            ],
            "recommended_next_step": "Check payment gateway logs for PAY-1002 and issue manual credit if required",
            "priority": "high",
            "risk_score": 0.85,
            "handoff_at": "2026-11-23T12:00:00Z",
        },
        "claimed_by": None,
        "claimed_at": None,
    }
]


async def enqueue_escalation(
    state: AgentState,
    handoff_package: dict[str, Any],
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
) -> uuid.UUID:
    """
    Create an escalation record in the DB and notify the staff SSE channel.
    Falls back to _DEMO_ESCALATIONS when DB is unavailable in DEMO_MODE.
    Returns the escalation_id.
    """
    from app.config import settings
    from app.db.session import is_real_session_down, mark_db_down

    escalation_id = uuid.uuid4()
    now = clock.now()
    priority = handoff_package.get("priority", "normal")
    reason = state.escalate_reason or "unspecified"
    issue_id = state.matched_issue_id or uuid.uuid4()

    pkg_with_conv = {
        **handoff_package,
        "conversation_id": str(state.conversation_id),
    }

    stored_db = False
    if not is_real_session_down(session):
        try:
            await session.execute(
                text("""
                    INSERT INTO escalations
                        (id, tenant_id, customer_id, issue_id,
                         reason, handoff_package, status,
                         queued_at, created_at)
                    VALUES
                        (:id, :tenant_id, :customer_id, :issue_id,
                         :reason, CAST(:package AS jsonb), 'queued',
                         :now, :now)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "id": escalation_id,
                    "tenant_id": tenant_id,
                    "customer_id": state.customer_id,
                    "issue_id": issue_id,
                    "reason": reason,
                    "package": json.dumps(pkg_with_conv, default=str),
                    "now": now,
                },
            )
            await session.commit()
            stored_db = True
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if not stored_db and settings.DEMO_MODE:
        _DEMO_ESCALATIONS.insert(0, {
            "id": str(escalation_id),
            "customer_id": str(state.customer_id),
            "issue_id": str(issue_id),
            "reason": reason,
            "status": "queued",
            "priority": priority,
            "queued_at": now.isoformat(),
            "created_at": now.isoformat(),
            "handoff_package": pkg_with_conv,
            "claimed_by": None,
            "claimed_at": None,
        })

    # Notify staff SSE channel
    await event_bus.publish(STAFF_CHANNEL, {
        "type": "escalation",
        "escalation_id": str(escalation_id),
        "conversation_id": str(state.conversation_id),
        "customer_id": str(state.customer_id),
        "priority": priority,
        "reason": reason,
        "queued_at": now.isoformat(),
    })

    return escalation_id

