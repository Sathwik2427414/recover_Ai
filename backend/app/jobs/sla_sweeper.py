"""
SLA sweeper job - SPEC.md section 3.1.
Runs every SLA_SWEEP_MINUTES. Finds open issues past SLA thresholds
and auto-escalates them even if the customer never returns.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import text

from app.config import settings
from app.core import clock
from app.db.session import async_session_factory

logger = logging.getLogger(__name__)

# Default tenant for MVP (single-tenant)
_MVP_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


async def run_sla_sweep() -> None:
    """
    Check all open issues and escalate those past SLA.
    Skips issues already in queued/claimed escalation.
    """
    now = clock.now()
    logger.info("SLA sweep started at %s", now.isoformat())

    async with async_session_factory() as session:
        # Find issues past SLA with no active escalation
        rows = (await session.execute(
            text("""
                SELECT i.id, i.tenant_id, i.customer_id, i.summary,
                       i.contact_count, i.progress_score,
                       i.last_contact_at, i.entities
                FROM issues i
                WHERE i.status = 'open'
                  AND i.last_contact_at IS NOT NULL
                  AND i.last_contact_at < :payment_cutoff
                  AND NOT EXISTS (
                      SELECT 1 FROM escalations e
                      WHERE e.issue_id = i.id
                        AND e.status IN ('queued', 'claimed')
                  )
                LIMIT 100
            """),
            {
                "payment_cutoff": _subtract_hours(now, settings.SLA_HOURS_PAYMENT),
            },
        )).mappings().all()

        escalated = 0
        for row in rows:
            try:
                await _escalate_sla(session, row, now)
                escalated += 1
            except Exception:
                logger.exception("Failed to SLA-escalate issue %s", row["id"])

    logger.info("SLA sweep complete: %d issues escalated", escalated)


def _subtract_hours(dt, hours: int):
    from datetime import timedelta
    return dt - timedelta(hours=hours)


async def _escalate_sla(session, issue_row: dict, now) -> None:
    """Create an escalation record for an SLA breach."""
    import json
    from app.core.sse import event_bus
    from app.handoff.queue import STAFF_CHANNEL

    escalation_id = uuid.uuid4()
    handoff_package = {
        "customer_id": str(issue_row["customer_id"]),
        "issue_id": str(issue_row["id"]),
        "issue_summary": issue_row["summary"] or "",
        "contact_count": issue_row["contact_count"],
        "progress_score": float(issue_row["progress_score"] or 0),
        "escalate_reason": "sla_breach",
        "sla_breach_at": now.isoformat(),
        "recommended_next_step": (
            f"SLA breach: issue open for more than {settings.SLA_HOURS_PAYMENT}h "
            f"with no resolution. Assign to agent immediately."
        ),
        "priority": "high",
        "risk_score": 0.7,
        "handoff_at": now.isoformat(),
        "conversation_history": [],
        "customer_email": "",
    }

    await session.execute(
        text("""
            INSERT INTO escalations
                (id, tenant_id, customer_id, issue_id,
                 reason, handoff_package, status,
                 queued_at, created_at)
            VALUES
                (:id, :tenant_id, :customer_id, :issue_id,
                 'sla_breach', CAST(:package AS jsonb), 'queued',
                 :now, :now)
            ON CONFLICT DO NOTHING
        """),
        {
            "id": escalation_id,
            "tenant_id": issue_row["tenant_id"],
            "customer_id": issue_row["customer_id"],
            "issue_id": issue_row["id"],
            "package": json.dumps(handoff_package),
            "now": now,
        },
    )

    # Mark issue as escalated
    await session.execute(
        text("""
            UPDATE issues SET status = 'escalated', last_seen_at = :now
            WHERE id = :id
        """),
        {"id": issue_row["id"], "now": now},
    )
    await session.commit()

    # Notify staff
    await event_bus.publish(STAFF_CHANNEL, {
        "type": "sla_escalation",
        "escalation_id": str(escalation_id),
        "issue_id": str(issue_row["id"]),
        "priority": "high",
        "reason": "sla_breach",
    })

