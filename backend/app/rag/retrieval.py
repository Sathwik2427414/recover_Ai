"""
Hybrid retrieval engine - SPEC.md sections 9.3, 12.
Combines:
  1. Vector search (cosine similarity via pgvector HNSW index)
  2. Keyword search (pg_trgm similarity + tsvector GIN index)
  3. RRF fusion (Reciprocal Rank Fusion)

Returns ranked RetrievedChunk objects with confidence scores.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.embeddings import EmbeddingClient


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    chunk_index: int
    content: str
    score: float          # fused score in [0, 1]
    vector_rank: int | None = None
    keyword_rank: int | None = None
    metadata: dict = field(default_factory=dict)


# RRF constant — standard choice
_RRF_K = 60


def _rrf_score(rank: int) -> float:
    return 1.0 / (_RRF_K + rank)


class HybridRetriever:
    """
    Hybrid retrieval combining pgvector ANN search with pg_trgm keyword search,
    fused via Reciprocal Rank Fusion.
    """

    def __init__(
        self,
        session: AsyncSession,
        tenant_id: uuid.UUID,
        embedding_client: EmbeddingClient,
    ) -> None:
        self._session = session
        self._tenant_id = tenant_id
        self._embedder = embedding_client

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        min_confidence: float | None = None,
    ) -> list[RetrievedChunk]:
        """
        Retrieve the top-k most relevant chunks for a query.

        Args:
            query: Natural language query string.
            top_k: Maximum results (defaults to settings.RETRIEVAL_TOP_K).
            min_confidence: Minimum confidence score (defaults to settings.RETRIEVAL_MIN_CONFIDENCE).

        Returns:
            List of RetrievedChunk sorted by descending score.
        """
        k = top_k or settings.RETRIEVAL_TOP_K
        min_conf = min_confidence if min_confidence is not None else settings.RETRIEVAL_MIN_CONFIDENCE

        # 1. Embed query
        query_embedding = await self._embedder.embed_one(query)

        from app.db.session import is_real_session_down, mark_db_down  # noqa: PLC0415

        if is_real_session_down(self._session):
            return await self._demo_retrieve(query, k, min_conf)

        # 2 & 3. Vector + Keyword search (with DEMO_MODE fallback when DB unavailable)
        try:
            vec_results = await self._vector_search(query_embedding, k * 2)
            kw_results = await self._keyword_search(query, k * 2)
        except Exception:
            mark_db_down(self._session)
            if not settings.DEMO_MODE:
                raise
            return await self._demo_retrieve(query, k, min_conf)

        # 4. Fuse via RRF
        fused = self._fuse(vec_results, kw_results)

        # 5. Filter by confidence and return top-k
        return [r for r in fused[:k] if r.score >= min_conf]

    async def _demo_retrieve(
        self, query: str, k: int, min_conf: float
    ) -> list[RetrievedChunk]:
        """Keyword + overlap retrieval over demo KB docs when DB is unavailable."""
        import re  # noqa: PLC0415
        from app.api.kb import get_demo_kb_chunks  # noqa: PLC0415

        stop = {
            "the", "is", "at", "which", "on", "a", "an", "and", "or", "to",
            "in", "for", "of", "my", "your", "can", "i", "how", "what", "when",
            "do", "you", "it", "are", "with", "be",
        }
        q_tokens = {
            w for w in re.findall(r"[a-z0-9]{2,}", query.lower()) if w not in stop
        }
        if not q_tokens:
            return []

        scored: list[RetrievedChunk] = []
        for row in get_demo_kb_chunks():
            content = row["content"]
            c_tokens = set(re.findall(r"[a-z0-9]{2,}", content.lower()))
            overlap = q_tokens & c_tokens
            if not overlap:
                continue
            # Weighted score: fraction of meaningful query words matched + title boost
            title_tokens = set(re.findall(r"[a-z0-9]{2,}", row["document_title"].lower()))
            title_boost = 0.15 if (q_tokens & title_tokens) else 0.0
            score = min((len(overlap) / len(q_tokens)) * 0.85 + title_boost, 0.99)
            if score >= min_conf:
                scored.append(RetrievedChunk(
                    chunk_id=row["chunk_id"],
                    document_id=row["document_id"],
                    document_title=row["document_title"],
                    chunk_index=row["chunk_index"],
                    content=content,
                    score=score,
                    vector_rank=1,
                    keyword_rank=1,
                    metadata=dict(row.get("metadata") or {}),
                ))

        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[:k]

    async def _vector_search(
        self, embedding: list[float], limit: int
    ) -> list[dict]:
        vec_str = f"[{','.join(str(x) for x in embedding)}]"
        result = await self._session.execute(
            text("""
                SELECT
                    c.id          AS chunk_id,
                    c.document_id,
                    d.title       AS document_title,
                    c.chunk_index,
                    c.content,
                    c.metadata,
                    1 - (c.embedding <=> CAST(:embedding AS vector)) AS cosine_sim
                FROM kb_chunks c
                JOIN kb_documents d ON d.id = c.document_id
                WHERE c.tenant_id = :tenant_id
                  AND d.status = 'ready'
                  AND c.embedding IS NOT NULL
                ORDER BY c.embedding <=> CAST(:embedding AS vector)
                LIMIT :limit
            """),
            {"embedding": vec_str, "tenant_id": self._tenant_id, "limit": limit},
        )
        return [dict(r) for r in result.mappings()]

    async def _keyword_search(self, query: str, limit: int) -> list[dict]:
        result = await self._session.execute(
            text("""
                SELECT
                    c.id          AS chunk_id,
                    c.document_id,
                    d.title       AS document_title,
                    c.chunk_index,
                    c.content,
                    c.metadata,
                    ts_rank_cd(c.tsv, plainto_tsquery('english', :query)) AS kw_score
                FROM kb_chunks c
                JOIN kb_documents d ON d.id = c.document_id
                WHERE c.tenant_id = :tenant_id
                  AND d.status = 'ready'
                  AND c.tsv @@ plainto_tsquery('english', :query)
                ORDER BY kw_score DESC
                LIMIT :limit
            """),
            {"query": query, "tenant_id": self._tenant_id, "limit": limit},
        )
        return [dict(r) for r in result.mappings()]

    def _fuse(
        self,
        vec_results: list[dict],
        kw_results: list[dict],
    ) -> list[RetrievedChunk]:
        """Reciprocal Rank Fusion of vector + keyword result lists."""
        scores: dict[uuid.UUID, float] = {}
        vec_rank: dict[uuid.UUID, int] = {}
        kw_rank: dict[uuid.UUID, int] = {}
        rows: dict[uuid.UUID, dict] = {}

        for rank, row in enumerate(vec_results, start=1):
            cid = row["chunk_id"]
            scores[cid] = scores.get(cid, 0.0) + _rrf_score(rank)
            vec_rank[cid] = rank
            rows[cid] = row

        for rank, row in enumerate(kw_results, start=1):
            cid = row["chunk_id"]
            scores[cid] = scores.get(cid, 0.0) + _rrf_score(rank)
            kw_rank[cid] = rank
            rows.setdefault(cid, row)

        # Normalise scores to [0, 1] using max possible (rank=1 in both)
        max_score = _rrf_score(1) * 2
        sorted_ids = sorted(scores, key=lambda c: scores[c], reverse=True)

        results = []
        for cid in sorted_ids:
            row = rows[cid]
            results.append(RetrievedChunk(
                chunk_id=cid,
                document_id=row["document_id"],
                document_title=row["document_title"],
                chunk_index=row["chunk_index"],
                content=row["content"],
                score=min(scores[cid] / max_score, 1.0),
                vector_rank=vec_rank.get(cid),
                keyword_rank=kw_rank.get(cid),
                metadata=dict(row.get("metadata") or {}),
            ))
        return results

