"""Message repository - SPEC.md section 7."""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class MessageRepository(BaseRepository):

    async def get_next_seq(self, conversation_id: uuid.UUID) -> int:
        result = await self._session.execute(
            text("""
                SELECT COALESCE(MAX(seq), 0) + 1
                FROM messages
                WHERE conversation_id = :conv_id
            """),
            {"conv_id": conversation_id},
        )
        return result.scalar()

    async def create(
        self,
        *,
        conversation_id: uuid.UUID,
        customer_id: uuid.UUID,
        role: str,
        content: str,
        content_redacted: Optional[str] = None,
    ) -> dict:
        params = self._require_customer(customer_id)
        seq = await self.get_next_seq(conversation_id)
        params.update(
            id=uuid.uuid4(),
            conversation_id=conversation_id,
            seq=seq,
            role=role,
            content=content,
            content_redacted=content_redacted,
        )
        await self._session.execute(
            text("""
                INSERT INTO messages
                    (id, conversation_id, tenant_id, customer_id, seq,
                     role, content, content_redacted)
                VALUES
                    (:id, :conversation_id, :tenant_id, :customer_id, :seq,
                     :role, :content, :content_redacted)
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"], customer_id)

    async def get_by_id(
        self, message_id: uuid.UUID, customer_id: uuid.UUID
    ) -> Optional[dict]:
        params = self._require_customer(customer_id)
        params["message_id"] = message_id
        result = await self._session.execute(
            text("""
                SELECT id, conversation_id, tenant_id, customer_id, seq,
                       role, content, content_redacted, created_at
                FROM messages
                WHERE id = :message_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def list_for_conversation(
        self,
        conversation_id: uuid.UUID,
        customer_id: uuid.UUID,
        limit: int = 50,
        before_seq: Optional[int] = None,
    ) -> list[dict]:
        params = self._require_customer(customer_id)
        params["conversation_id"] = conversation_id
        params["limit"] = limit
        if before_seq is not None:
            params["before_seq"] = before_seq
            seq_filter = "AND seq < :before_seq"
        else:
            seq_filter = ""
        result = await self._session.execute(
            text(f"""
                SELECT id, conversation_id, seq, role, content, created_at
                FROM messages
                WHERE conversation_id = :conversation_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
                  {seq_filter}
                ORDER BY seq ASC
                LIMIT :limit
            """),
            params,
        )
        return [dict(r) for r in result.mappings()]

