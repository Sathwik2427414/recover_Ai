"""Turn audit repository - SPEC.md section 7."""
from __future__ import annotations

import json
import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class AuditRepository(BaseRepository):

    async def create_turn_audit(
        self,
        *,
        conversation_id: uuid.UUID,
        message_id: Optional[uuid.UUID] = None,
        graph_state: Optional[dict] = None,
        guard_flags: Optional[dict] = None,
        latency_ms: Optional[int] = None,
    ) -> dict:
        params = self._require_tenant()
        params["id"] = uuid.uuid4()
        params["conversation_id"] = conversation_id
        params["message_id"] = message_id
        params["graph_state"] = json.dumps(graph_state or {})
        params["guard_flags"] = json.dumps(guard_flags or {})
        params["latency_ms"] = latency_ms
        await self._session.execute(
            text("""
                INSERT INTO turn_audit
                    (id, tenant_id, conversation_id, message_id,
                     graph_state, guard_flags, latency_ms)
                VALUES
                    (:id, :tenant_id, :conversation_id, :message_id,
                     CAST(:graph_state AS jsonb), CAST(:guard_flags AS jsonb), :latency_ms)
            """),
            params,
        )
        await self._session.commit()
        return {"id": params["id"], "conversation_id": conversation_id}

