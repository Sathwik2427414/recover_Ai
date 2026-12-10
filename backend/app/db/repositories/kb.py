"""Knowledge-base repository - SPEC.md section 7."""
from __future__ import annotations

import json
import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class KBRepository(BaseRepository):

    # ------------------------------------------------------------------
    # Documents
    # ------------------------------------------------------------------

    async def create_document(
        self,
        *,
        title: str,
        source_path: Optional[str] = None,
        doc_type: str = "unknown",
    ) -> dict:
        params = self._require_tenant()
        params["id"] = uuid.uuid4()
        params["title"] = title
        params["source_path"] = source_path
        params["doc_type"] = doc_type
        await self._session.execute(
            text("""
                INSERT INTO kb_documents (id, tenant_id, title, source_path, doc_type)
                VALUES (:id, :tenant_id, :title, :source_path, :doc_type)
            """),
            params,
        )
        await self._session.commit()
        return await self.get_document(params["id"])

    async def get_document(self, doc_id: uuid.UUID) -> Optional[dict]:
        params = self._require_tenant()
        params["doc_id"] = doc_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, title, source_path, doc_type,
                       status, created_at, processed_at
                FROM kb_documents
                WHERE id = :doc_id AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def list_documents(self, limit: int = 50, offset: int = 0) -> list[dict]:
        params = self._require_tenant()
        params["limit"] = limit
        params["offset"] = offset
        result = await self._session.execute(
            text("""
                SELECT id, title, doc_type, status, created_at, processed_at
                FROM kb_documents
                WHERE tenant_id = :tenant_id
                ORDER BY created_at DESC
                LIMIT :limit OFFSET :offset
            """),
            params,
        )
        return [dict(r) for r in result.mappings()]

    async def update_document_status(
        self,
        doc_id: uuid.UUID,
        status: str,
        processed_at=None,
    ) -> None:
        params = self._require_tenant()
        params["doc_id"] = doc_id
        params["status"] = status
        params["processed_at"] = processed_at
        await self._session.execute(
            text("""
                UPDATE kb_documents
                SET status = :status, processed_at = :processed_at
                WHERE id = :doc_id AND tenant_id = :tenant_id
            """),
            params,
        )
        await self._session.commit()

    # ------------------------------------------------------------------
    # Chunks
    # ------------------------------------------------------------------

    async def create_chunk(
        self,
        *,
        document_id: uuid.UUID,
        chunk_index: int,
        content: str,
        metadata: Optional[dict] = None,
    ) -> dict:
        params = self._require_tenant()
        params["id"] = uuid.uuid4()
        params["document_id"] = document_id
        params["chunk_index"] = chunk_index
        params["content"] = content
        params["metadata"] = json.dumps(metadata or {})
        await self._session.execute(
            text("""
                INSERT INTO kb_chunks
                    (id, tenant_id, document_id, chunk_index, content, metadata)
                VALUES
                    (:id, :tenant_id, :document_id, :chunk_index, :content, CAST(:metadata AS jsonb))
            """),
            params,
        )
        await self._session.commit()
        return {"id": params["id"], "document_id": document_id,
                "chunk_index": chunk_index, "content": content}

    async def count_chunks(self, document_id: uuid.UUID) -> int:
        params = self._require_tenant()
        params["document_id"] = document_id
        result = await self._session.execute(
            text("""
                SELECT COUNT(*) FROM kb_chunks
                WHERE document_id = :document_id AND tenant_id = :tenant_id
            """),
            params,
        )
        return result.scalar() or 0

