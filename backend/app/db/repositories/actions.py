"""Action repository - SPEC.md section 7.
Every action row represents one real tool call; the output guard reads
these rows to verify claims before allowing a reply.
"""
from __future__ import annotations

import json
import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class ActionRepository(BaseRepository):

    async def create(
        self,
        *,
        customer_id: uuid.UUID,
        conversation_id: uuid.UUID,
        message_id: Optional[uuid.UUID],
        tool_name: str,
        tool_input: dict,
        tool_result: Optional[dict] = None,
        fingerprint: Optional[str] = None,
        status: str = "pending",
    ) -> dict:
        params = self._require_customer(customer_id)
        params["id"] = uuid.uuid4()
        params["conversation_id"] = conversation_id
        params["message_id"] = message_id
        params["tool_name"] = tool_name
        params["tool_input"] = json.dumps(tool_input)
        params["tool_result"] = json.dumps(tool_result) if tool_result else None
        params["fingerprint"] = fingerprint
        params["status"] = status
        await self._session.execute(
            text("""
                INSERT INTO actions
                    (id, tenant_id, customer_id, conversation_id, message_id,
                     tool_name, tool_input, tool_result, fingerprint, status)
                VALUES
                    (:id, :tenant_id, :customer_id, :conversation_id, :message_id,
                     :tool_name, CAST(:tool_input AS jsonb), CAST(:tool_result AS jsonb),
                     :fingerprint, :status)
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"], customer_id)

    async def update_result(
        self,
        action_id: uuid.UUID,
        customer_id: uuid.UUID,
        *,
        tool_result: dict,
        fingerprint: Optional[str],
        status: str,
    ) -> None:
        params = self._require_customer(customer_id)
        params["action_id"] = action_id
        params["tool_result"] = json.dumps(tool_result)
        params["fingerprint"] = fingerprint
        params["status"] = status
        await self._session.execute(
            text("""
                UPDATE actions
                SET tool_result = CAST(:tool_result AS jsonb),
                    fingerprint = :fingerprint,
                    status = :status
                WHERE id = :action_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        await self._session.commit()

    async def get_by_id(
        self, action_id: uuid.UUID, customer_id: uuid.UUID
    ) -> Optional[dict]:
        params = self._require_customer(customer_id)
        params["action_id"] = action_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, customer_id, conversation_id, message_id,
                       tool_name, tool_input, tool_result, fingerprint, status, created_at
                FROM actions
                WHERE id = :action_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def list_for_conversation(
        self, conversation_id: uuid.UUID, customer_id: uuid.UUID
    ) -> list[dict]:
        params = self._require_customer(customer_id)
        params["conversation_id"] = conversation_id
        result = await self._session.execute(
            text("""
                SELECT id, tool_name, tool_input, tool_result, fingerprint, status, created_at
                FROM actions
                WHERE conversation_id = :conversation_id
                  AND tenant_id = :tenant_id
                  AND customer_id = :customer_id
                ORDER BY created_at ASC
            """),
            params,
        )
        return [dict(r) for r in result.mappings()]

