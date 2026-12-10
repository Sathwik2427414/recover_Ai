"""
Ingestion pipeline - SPEC.md section 12.
parse → chunk → embed → store in kb_chunks.

The pipeline is called from:
  - The KB upload endpoint (async task after 202 response)
  - The seed script

Usage:
    pipeline = IngestionPipeline(session, tenant_id, embedding_client)
    await pipeline.ingest(doc_id, content_bytes, filename)
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.embeddings import EmbeddingClient
from app.db.repositories.kb import KBRepository
from app.rag.ingest.chunker import chunk_text
from app.rag.ingest.parsers import parse_document


class IngestionPipeline:
    def __init__(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        embedding_client: EmbeddingClient,
        chunk_max_tokens: int = 512,
        chunk_overlap_tokens: int = 64,
        batch_size: int = 32,
    ) -> None:
        self._session = session
        self._tenant_id = tenant_id
        self._embedder = embedding_client
        self._chunk_max = chunk_max_tokens
        self._chunk_overlap = chunk_overlap_tokens
        self._batch_size = batch_size

    async def ingest(
        self,
        doc_id: uuid.UUID,
        content: bytes,
        filename: str,
    ) -> int:
        """
        Full ingestion:
          1. Parse bytes → plain text
          2. Chunk text → overlapping windows
          3. Embed chunks in batches
          4. Store chunk rows with embeddings
          5. Mark document as 'ready'

        Returns the number of chunks stored.
        """
        repo = KBRepository(self._session, self._tenant_id)

        # Mark as processing
        await repo.update_document_status(doc_id, "processing")

        try:
            # 1. Parse
            text = parse_document(content, filename)
            if not text.strip():
                await repo.update_document_status(doc_id, "error", clock.now())
                return 0

            # 2. Chunk
            chunks = chunk_text(
                text,
                max_tokens=self._chunk_max,
                overlap_tokens=self._chunk_overlap,
                doc_metadata={"source": filename},
            )

            if not chunks:
                await repo.update_document_status(doc_id, "error", clock.now())
                return 0

            # 3. Embed in batches then store
            stored = 0
            for batch_start in range(0, len(chunks), self._batch_size):
                batch = chunks[batch_start: batch_start + self._batch_size]
                texts = [c.text for c in batch]
                embeddings = await self._embedder.embed(texts)

                for chunk, embedding in zip(batch, embeddings):
                    await self._store_chunk(repo, doc_id, chunk, embedding)
                    stored += 1

            # 4. Mark ready
            await repo.update_document_status(doc_id, "ready", clock.now())
            return stored

        except Exception:
            await repo.update_document_status(doc_id, "error", clock.now())
            raise

    async def _store_chunk(self, repo, doc_id, chunk, embedding: list[float]) -> None:
        """Store a single chunk with its embedding vector via raw SQL."""
        import json
        from sqlalchemy import text

        chunk_id = uuid.uuid4()
        await self._session.execute(
            text("""
                INSERT INTO kb_chunks
                    (id, tenant_id, document_id, chunk_index, content, embedding, metadata)
                VALUES
                    (:id, :tenant_id, :doc_id, :idx, :content,
                     CAST(:embedding AS vector), CAST(:metadata AS jsonb))
            """),
            {
                "id": chunk_id,
                "tenant_id": self._tenant_id,
                "doc_id": doc_id,
                "idx": chunk.index,
                "content": chunk.text,
                "embedding": f"[{','.join(str(x) for x in embedding)}]",
                "metadata": json.dumps(chunk.metadata),
            },
        )
        await self._session.commit()

