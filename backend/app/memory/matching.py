"""
Issue matching engine - SPEC.md section 5 (memory, matching, counters).

Two-pass matching:
  1. Structured match: entity overlap (order/payment/ticket IDs in JSONB).
  2. Semantic match: embedding cosine similarity on issue summary embeddings.

Thresholds from config:
  MATCH_SEMANTIC_MIN  - minimum cosine similarity to consider a match
  MATCH_CONFIRM_MIN   - similarity at or above this → confirmed match
  MATCH_AMBIGUITY_GAP - if top-2 scores differ by less than this → ambiguous
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.embeddings import EmbeddingClient
from app.memory.entities import ExtractedEntities


class MatchStatus(str, Enum):
    CONFIRMED = "confirmed"
    AMBIGUOUS = "ambiguous"
    NONE = "none"


@dataclass
class MatchResult:
    status: MatchStatus
    issue_id: Optional[uuid.UUID]
    score: float
    method: str  # "entity" | "semantic" | "none"


async def find_matching_issue(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    entities: ExtractedEntities,
    message_embedding: list[float],
    embedding_client: EmbeddingClient,
) -> MatchResult:
    """
    Find the best matching open/stalled issue for the customer.
    Returns a MatchResult with the issue_id if found.
    """
    # Pass 1: structured entity match
    if not entities.is_empty():
        result = await _entity_match(
            session=session,
            tenant_id=tenant_id,
            customer_id=customer_id,
            entities=entities,
        )
        if result.status != MatchStatus.NONE:
            return result

    # Pass 2: semantic match
    return await _semantic_match(
        session=session,
        tenant_id=tenant_id,
        customer_id=customer_id,
        embedding=message_embedding,
    )


async def _entity_match(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    entities: ExtractedEntities,
) -> MatchResult:
    """Find issues that share entity IDs with the current message."""
    # Build JSONB overlap condition
    # We check if any entity from the current message appears in entities JSONB
    conditions = []
    params: dict = {"tenant_id": tenant_id, "customer_id": customer_id}

    if entities.order_ids:
        for i, oid in enumerate(entities.order_ids):
            key = f"oid_{i}"
            conditions.append(f"entities->'order_ids' ? :{key}")
            params[key] = oid

    if entities.payment_ids:
        for i, pid in enumerate(entities.payment_ids):
            key = f"pid_{i}"
            conditions.append(f"entities->'payment_ids' ? :{key}")
            params[key] = pid

    if entities.ticket_ids:
        for i, tid in enumerate(entities.ticket_ids):
            key = f"tid_{i}"
            conditions.append(f"entities->'ticket_ids' ? :{key}")
            params[key] = tid

    if not conditions:
        return MatchResult(status=MatchStatus.NONE, issue_id=None, score=0.0, method="none")

    where_clause = " OR ".join(conditions)
    q = text(f"""
        SELECT id FROM issues
        WHERE tenant_id = :tenant_id
          AND customer_id = :customer_id
          AND status IN ('open', 'escalated')
          AND ({where_clause})
        ORDER BY COALESCE(last_contact_at, last_seen_at) DESC
        LIMIT 2
    """)
    rows = (await session.execute(q, params)).mappings().all()

    if not rows:
        return MatchResult(status=MatchStatus.NONE, issue_id=None, score=0.0, method="none")

    if len(rows) == 1:
        return MatchResult(
            status=MatchStatus.CONFIRMED,
            issue_id=rows[0]["id"],
            score=1.0,
            method="entity",
        )

    # Multiple matches → ambiguous
    return MatchResult(
        status=MatchStatus.AMBIGUOUS,
        issue_id=rows[0]["id"],
        score=0.9,
        method="entity",
    )


async def _semantic_match(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    embedding: list[float],
) -> MatchResult:
    """Find issues via cosine similarity on summary embeddings."""
    if not embedding:
        return MatchResult(status=MatchStatus.NONE, issue_id=None, score=0.0, method="none")

    vec_literal = "[" + ",".join(str(x) for x in embedding) + "]"
    q = text(f"""
        SELECT id,
               1 - (summary_embedding <=> '{vec_literal}'::vector) AS score
        FROM issues
        WHERE tenant_id = :tenant_id
          AND customer_id = :customer_id
          AND status IN ('open', 'escalated')
          AND summary_embedding IS NOT NULL
        ORDER BY summary_embedding <=> '{vec_literal}'::vector
        LIMIT 3
    """)
    rows = (await session.execute(q, {"tenant_id": tenant_id, "customer_id": customer_id})).mappings().all()

    if not rows:
        return MatchResult(status=MatchStatus.NONE, issue_id=None, score=0.0, method="none")

    top_score = float(rows[0]["score"])

    if top_score < settings.MATCH_SEMANTIC_MIN:
        return MatchResult(status=MatchStatus.NONE, issue_id=None, score=top_score, method="none")

    if len(rows) >= 2:
        second_score = float(rows[1]["score"])
        gap = top_score - second_score
        if gap < settings.MATCH_AMBIGUITY_GAP and top_score < settings.MATCH_CONFIRM_MIN:
            return MatchResult(
                status=MatchStatus.AMBIGUOUS,
                issue_id=rows[0]["id"],
                score=top_score,
                method="semantic",
            )

    if top_score >= settings.MATCH_CONFIRM_MIN:
        status = MatchStatus.CONFIRMED
    else:
        status = MatchStatus.CONFIRMED  # above MIN but below CONFIRM — still use it

    return MatchResult(
        status=status,
        issue_id=rows[0]["id"],
        score=top_score,
        method="semantic",
    )

