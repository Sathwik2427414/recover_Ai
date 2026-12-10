"""Conversation repository - SPEC.md section 7."""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class ConversationRepository(BaseRepository):

    async def create(self, customer_id: uuid.UUID, channel: str = "web") -> dict:
        params = self._require_customer(customer_id)
        params["id"] = uuid.uuid4()
        params["channel"] = channel
        await self._session.execute(
            text("""
                INSERT INTO conversations (id, tenant_id, customer_id, channel)
                VALUES (:id, :tenant_id, :customer_id, :channel)
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"], customer_id)

    async def get_by_id(
        self, conversation_id: uuid.UUID, customer_id: uuid.UUID
    ) -> Optional[dict]:
        params = self._require_customer(customer_id)
        params["conversation_id"] = conversation_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, customer_id, channel, status,
                       last_message_at, created_at
                FROM conversations
                WHERE id = :conversation_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def get_by_id_staff(self, conversation_id: uuid.UUID) -> Optional[dict]:
        """Staff view — no customer_id filter, but still tenant-scoped."""
        params = self._require_tenant()
        params["conversation_id"] = conversation_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, customer_id, channel, status,
                       last_message_at, created_at
                FROM conversations
                WHERE id = :conversation_id AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def list_for_customer(
        self, customer_id: uuid.UUID, limit: int = 20, offset: int = 0
    ) -> list[dict]:
        params = self._require_customer(customer_id)
        params["limit"] = limit
        params["offset"] = offset
        result = await self._session.execute(
            text("""
                SELECT id, channel, status, last_message_at, created_at
                FROM conversations
                WHERE tenant_id = :tenant_id AND customer_id = :customer_id
                ORDER BY COALESCE(last_message_at, created_at) DESC, created_at DESC
                LIMIT :limit OFFSET :offset
            """),
            params,
        )
        return [dict(r) for r in result.mappings()]

    async def update_last_message(
        self, conversation_id: uuid.UUID, ts
    ) -> None:
        params = self._require_tenant()
        params["conversation_id"] = conversation_id
        params["ts"] = ts
        await self._session.execute(
            text("""
                UPDATE conversations
                SET last_message_at = :ts
                WHERE id = :conversation_id AND tenant_id = :tenant_id
            """),
            params,
        )
        await self._session.commit()

    async def set_status(self, conversation_id: uuid.UUID, status: str) -> None:
        params = self._require_tenant()
        params["conversation_id"] = conversation_id
        params["status"] = status
        await self._session.execute(
            text("""
                UPDATE conversations
                SET status = :status
                WHERE id = :conversation_id AND tenant_id = :tenant_id
            """),
            params,
        )
        await self._session.commit()

    async def delete(self, conversation_id: uuid.UUID, customer_id: uuid.UUID) -> bool:
        """Delete a customer's conversation and its dependent rows."""
        if not await self.get_by_id(conversation_id, customer_id):
            return False
        params = self._require_customer(customer_id)
        params["conversation_id"] = conversation_id
        # message_embeddings and issue_messages cascade from messages.
        for table in ("actions", "feedback", "turn_audit", "messages"):
            await self._session.execute(
                text(f"DELETE FROM {table} WHERE conversation_id = :conversation_id"),
                params,
            )
        await self._session.execute(
            text("""
                DELETE FROM conversations
                WHERE id = :conversation_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        await self._session.commit()
        return True


