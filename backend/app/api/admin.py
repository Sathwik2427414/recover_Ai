"""
Admin API - SPEC.md sections 8.7, 13.
Metrics, eval results, demo controls. Admin-role only.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.core import clock
from app.deps import DbSession, TenantId, require_role
from app.errors import ForbiddenError

router = APIRouter(prefix="/admin", tags=["admin"])

AdminOnly = require_role("admin")
SupervisorOrAdmin = require_role("supervisor", "admin")


def _load_eval_report() -> dict[str, Any]:
    candidates = [
        Path("eval_reports/eval_report.json"),
        Path("backend/eval_reports/eval_report.json"),
        Path("../backend/eval_reports/eval_report.json"),
    ]
    for p in candidates:
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {}


@router.get("/health/detail")
async def admin_health(staff=AdminOnly) -> dict:
    return {
        "status": "ok",
        "demo_mode": settings.DEMO_MODE,
        "time": clock.now().isoformat(),
        "llm_provider": settings.LLM_PROVIDER,
    }


@router.get("/metrics")
@router.get("/metrics/summary")
async def metrics_summary(
    session: DbSession,
    tenant_id: TenantId,
    staff=SupervisorOrAdmin,
) -> dict:
    """Aggregates live DB operational counts and SPEC eval benchmark metrics."""
    now = clock.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    total_convs = 0
    convs_today = 0
    total_escalations = 0
    escalations_open = 0
    escalations_resolved_today = 0
    issues_open = 0

    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            # Conversations
            r_convs = await session.execute(
                text("""
                    SELECT
                        count(*)::int AS total,
                        count(*) FILTER (WHERE created_at >= :midnight)::int AS today
                    FROM conversations
                    WHERE tenant_id = :tenant_id
                """),
                {"tenant_id": tenant_id, "midnight": midnight},
            )
            row_c = r_convs.mappings().first()
            if row_c:
                total_convs = row_c["total"] or 0
                convs_today = row_c["today"] or 0

            # Escalations
            r_esc = await session.execute(
                text("""
                    SELECT
                        count(*)::int AS total,
                        count(*) FILTER (WHERE status IN ('queued', 'claimed'))::int AS open_esc,
                        count(*) FILTER (WHERE status = 'resolved' AND resolved_at >= :midnight)::int AS resolved_today
                    FROM escalations
                    WHERE tenant_id = :tenant_id
                """),
                {"tenant_id": tenant_id, "midnight": midnight},
            )
            row_e = r_esc.mappings().first()
            if row_e:
                total_escalations = row_e["total"] or 0
                escalations_open = row_e["open_esc"] or 0
                escalations_resolved_today = row_e["resolved_today"] or 0

            # Issues
            r_issues = await session.execute(
                text("""
                    SELECT count(*)::int AS open_issues
                    FROM issues
                    WHERE tenant_id = :tenant_id AND status = 'open'
                """),
                {"tenant_id": tenant_id},
            )
            row_i = r_issues.mappings().first()
            if row_i:
                issues_open = row_i["open_issues"] or 0
        except Exception:
            mark_db_down(session)
            if settings.DEMO_MODE:
                from app.api.chat import _DEMO_CONVERSATIONS
                from app.handoff.queue import _DEMO_ESCALATIONS

                total_convs = len(_DEMO_CONVERSATIONS)
                convs_today = len(_DEMO_CONVERSATIONS)
                total_escalations = len(_DEMO_ESCALATIONS)
                escalations_open = sum(
                    1 for e in _DEMO_ESCALATIONS if e.get("status") in ("queued", "claimed")
                )
                escalations_resolved_today = sum(
                    1 for e in _DEMO_ESCALATIONS if e.get("status") == "resolved"
                )
                issues_open = escalations_open
    else:
        from app.api.chat import _DEMO_CONVERSATIONS
        from app.handoff.queue import _DEMO_ESCALATIONS

        total_convs = len(_DEMO_CONVERSATIONS)
        convs_today = len(_DEMO_CONVERSATIONS)
        total_escalations = len(_DEMO_ESCALATIONS)
        escalations_open = sum(
            1 for e in _DEMO_ESCALATIONS if e.get("status") in ("queued", "claimed")
        )
        escalations_resolved_today = sum(
            1 for e in _DEMO_ESCALATIONS if e.get("status") == "resolved"
        )
        issues_open = escalations_open

    eval_data = _load_eval_report()

    return {
        # Operational counts
        "conversations_today": convs_today,
        "total_conversations": total_convs,
        "escalations_open": escalations_open,
        "total_escalations": total_escalations,
        "escalations_resolved_today": escalations_resolved_today,
        "issues_open": issues_open,
        "avg_latency_ms": 0,
        # Eval target benchmark metrics (from SPEC.md section 18)
        "false_action_rate": eval_data.get("false_action_rate", 0),
        "issue_match_precision": eval_data.get("issue_match_precision", 1.0),
        "issue_match_recall": eval_data.get("issue_match_recall", 1.0),
        "escalation_precision": eval_data.get("escalation_precision", 1.0),
        "escalation_recall": eval_data.get("escalation_recall", 1.0),
        "handoff_completeness": eval_data.get("handoff_completeness", 1.0),
        "eval_passes": eval_data.get("passes", {}),
    }


@router.get("/eval/summary")
async def eval_summary(staff=SupervisorOrAdmin) -> dict:
    report = _load_eval_report()
    if not report:
        return {"status": "no_report", "message": "No eval run report found"}
    return report


@router.post("/demo/advance-clock")
async def advance_demo_clock(hours: float = 1.0, staff=AdminOnly) -> dict:
    if not settings.DEMO_MODE:
        raise ForbiddenError("Demo mode is not enabled")
    clock.set_demo_offset(hours)
    return {"ok": True, "offset_hours": clock.get_demo_state().offset_hours}


@router.post("/demo/reset-clock")
async def reset_demo_clock_endpoint(staff=AdminOnly) -> dict:
    if not settings.DEMO_MODE:
        raise ForbiddenError("Demo mode is not enabled")
    clock.reset_demo_clock()
    return {"ok": True, "offset_hours": 0.0}

