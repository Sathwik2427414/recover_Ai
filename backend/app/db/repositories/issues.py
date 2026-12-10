"""Issue repository - SPEC.md section 7."""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class IssueRepository(BaseRepository):

    async def create(
        self,
        *,
        customer_id: uuid.UUID,
        summary: str,
        entities: Optional[dict] = None,
    ) -> dict:
        params = self._require_customer(customer_id)
        params["id"] = uuid.uuid4()
        params["summary"] = summary
        params["entities"] = entities or {}
        import json
        params["entities"] = json.dumps(params["entities"])
        await self._session.execute(
            text("""
                INSERT INTO issues
                    (id, tenant_id, customer_id, summary, entities)
                VALUES
                    (:id, :tenant_id, :customer_id, :summary, CAST(:entities AS jsonb))
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"], customer_id)

    async def get_by_id(
        self, issue_id: uuid.UUID, customer_id: uuid.UUID
    ) -> Optional[dict]:
        params = self._require_customer(customer_id)
        params["issue_id"] = issue_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, customer_id, summary, status,
                       contact_count, progress_score, priority_score,
                       entities, first_seen_at, last_seen_at, resolved_at
                FROM issues
                WHERE id = :issue_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def list_for_customer(
        self,
        customer_id: uuid.UUID,
        status: Optional[str] = None,
        limit: int = 20,
    ) -> list[dict]:
        params = self._require_customer(customer_id)
        params["limit"] = limit
        status_filter = ""
        if status:
            params["status"] = status
            status_filter = "AND status = :status"
        result = await self._session.execute(
            text(f"""
                SELECT id, summary, status, contact_count, progress_score,
                       priority_score, first_seen_at, last_seen_at
                FROM issues
                WHERE tenant_id = :tenant_id
                  AND customer_id = :customer_id
                  {status_filter}
                ORDER BY last_seen_at DESC
                LIMIT :limit
            """),
            params,
        )
        return [dict(r) for r in result.mappings()]

    async def get_active_for_customer(self, customer_id: uuid.UUID) -> list[dict]:
        return await self.list_for_customer(customer_id, status="open")

    async def update(self, issue_id: uuid.UUID, customer_id: uuid.UUID, **kwargs) -> Optional[dict]:
        """Update arbitrary fields. Only safe fields are allowed."""
        SAFE_FIELDS = {
            "status", "contact_count", "progress_score",
            "priority_score", "summary", "last_seen_at", "resolved_at",
        }
        updates = {k: v for k, v in kwargs.items() if k in SAFE_FIELDS}
        if not updates:
            return await self.get_by_id(issue_id, customer_id)

        set_clause = ", ".join(f"{k} = :{k}" for k in updates)
        params = self._require_customer(customer_id)
        params["issue_id"] = issue_id
        params.update(updates)
        await self._session.execute(
            text(f"""
                UPDATE issues
                SET {set_clause}
                WHERE id = :issue_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(issue_id, customer_id)

