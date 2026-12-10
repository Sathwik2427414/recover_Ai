"""
Issues API - SPEC.md section 8.
Customer-facing issue listing; staff can view full issue details.
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.db.repositories.issues import IssueRepository
from app.deps import CurrentCustomer, CurrentStaff, DbSession, TenantId
from app.errors import NotFoundError

router = APIRouter(prefix="/issues", tags=["issues"])


class IssueOut(BaseModel):
    id: str
    summary: str
    status: str
    contact_count: int
    progress_score: float
    priority_score: float
    first_seen_at: str
    last_seen_at: str


@router.get("", response_model=list[IssueOut])
async def list_issues(
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
    status: Optional[str] = Query(None),
) -> list[IssueOut]:
    from app.config import settings
    from app.db.session import is_real_session_down, mark_db_down
    from app.errors import ResolveAIError

    rows: list[dict] = []
    if not is_real_session_down(session):
        try:
            repo = IssueRepository(session, tenant_id)
            rows = await repo.list_for_customer(customer["customer_id"], status=status)
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise
    return [
        IssueOut(
            id=str(r["id"]),
            summary=r["summary"],
            status=r["status"],
            contact_count=r["contact_count"],
            progress_score=float(r["progress_score"]),
            priority_score=float(r["priority_score"]),
            first_seen_at=str(r["first_seen_at"]),
            last_seen_at=str(r["last_seen_at"]),
        )
        for r in rows
    ]

