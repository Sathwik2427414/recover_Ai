"""Escalation repository - SPEC.md section 7.
Partial unique index ensures at most one active escalation per issue.
"""
from __future__ import annotations

import json
import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class EscalationRepository(BaseRepository):

    async def create(
        self,
        *,
        customer_id: uuid.UUID,
        issue_id: uuid.UUID,
        reason: str,
        handoff_package: dict,
    ) -> dict:
        params = self._require_customer(customer_id)
        params["id"] = uuid.uuid4()
        params["issue_id"] = issue_id
        params["reason"] = reason
        params["handoff_package"] = json.dumps(handoff_package)
        await self._session.execute(
            text("""
                INSERT INTO escalations
                    (id, tenant_id, customer_id, issue_id, reason, handoff_package)
                VALUES
                    (:id, :tenant_id, :customer_id, :issue_id, :reason, CAST(:handoff_package AS jsonb))
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"])

    async def get_by_id(self, escalation_id: uuid.UUID) -> Optional[dict]:
        params = self._require_tenant()
        params["escalation_id"] = escalation_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, customer_id, issue_id, reason,
                       handoff_package, status, claimed_by, claimed_at,
                       resolved_at, created_at
                FROM escalations
                WHERE id = :escalation_id AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        if not row:
            return None
        d = dict(row)
        if isinstance(d.get("handoff_package"), str):
            try:
                d["handoff_package"] = json.loads(d["handoff_package"])
            except Exception:
                d["handoff_package"] = {}
        elif d.get("handoff_package") is None:
            d["handoff_package"] = {}
        return d

    async def get_active_for_issue(self, issue_id: uuid.UUID) -> Optional[dict]:
        params = self._require_tenant()
        params["issue_id"] = issue_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, customer_id, issue_id, reason,
                       handoff_package, status, claimed_by, claimed_at, created_at
                FROM escalations
                WHERE issue_id = :issue_id
                  AND tenant_id = :tenant_id
                  AND status IN ('queued', 'claimed')
            """),
            params,
        )
        row = result.mappings().first()
        if not row:
            return None
        d = dict(row)
        if isinstance(d.get("handoff_package"), str):
            try:
                d["handoff_package"] = json.loads(d["handoff_package"])
            except Exception:
                d["handoff_package"] = {}
        elif d.get("handoff_package") is None:
            d["handoff_package"] = {}
        return d

    async def claim(
        self, escalation_id: uuid.UUID, staff_id: uuid.UUID, claimed_at
    ) -> None:
        params = self._require_tenant()
        params["escalation_id"] = escalation_id
        params["staff_id"] = staff_id
        params["claimed_at"] = claimed_at
        await self._session.execute(
            text("""
                UPDATE escalations
                SET status = 'claimed',
                    claimed_by = :staff_id,
                    claimed_at = :claimed_at
                WHERE id = :escalation_id
                  AND tenant_id = :tenant_id
                  AND status = 'queued'
            """),
            params,
        )
        await self._session.commit()

    async def resolve(self, escalation_id: uuid.UUID, resolved_at) -> None:
        params = self._require_tenant()
        params["escalation_id"] = escalation_id
        params["resolved_at"] = resolved_at
        await self._session.execute(
            text("""
                UPDATE escalations
                SET status = 'resolved', resolved_at = :resolved_at
                WHERE id = :escalation_id AND tenant_id = :tenant_id
            """),
            params,
        )
        await self._session.commit()

    async def list_escalations(
        self, status: Optional[str] = "queued", limit: int = 50
    ) -> list[dict]:
        params = self._require_tenant()
        params["limit"] = limit
        if status == "active":
            where_sql = "WHERE e.tenant_id = :tenant_id AND e.status IN ('queued', 'claimed')"
        elif status and status != "all":
            params["status"] = status
            where_sql = "WHERE e.tenant_id = :tenant_id AND e.status = :status"
        else:
            where_sql = "WHERE e.tenant_id = :tenant_id"

        result = await self._session.execute(
            text(f"""
                SELECT e.id, e.customer_id, e.issue_id, e.reason, e.status,
                       e.handoff_package, e.claimed_by, e.claimed_at, e.created_at,
                       c.email AS customer_email
                FROM escalations e
                LEFT JOIN customers c ON c.id = e.customer_id
                {where_sql}
                ORDER BY e.created_at ASC
                LIMIT :limit
            """),
            params,
        )
        out = []
        for r in result.mappings():
            d = dict(r)
            if isinstance(d.get("handoff_package"), str):
                try:
                    d["handoff_package"] = json.loads(d["handoff_package"])
                except Exception:
                    d["handoff_package"] = {}
            elif d.get("handoff_package") is None:
                d["handoff_package"] = {}
            out.append(d)
        return out

    async def list_queued(self, limit: int = 50) -> list[dict]:
        return await self.list_escalations(status="queued", limit=limit)

