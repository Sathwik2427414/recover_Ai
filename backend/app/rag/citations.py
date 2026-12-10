"""
Confidence scoring and citation extraction - SPEC.md section 9.3.

confidence_score: single float in [0, 1] combining vector sim, keyword rank, and coverage.
Citations: map from chunk_id → passage snippet used in a reply.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.config import settings
from app.rag.retrieval import RetrievedChunk


@dataclass
class Citation:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    passage: str           # excerpt shown to the customer
    chunk_index: int
    score: float


def score_chunks(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """
    Re-rank chunks by a blended confidence score.
    Score = 0.7 * RRF_score + 0.3 * vector_boost
    where vector_boost rewards chunks found by both methods.
    """
    for chunk in chunks:
        both = (chunk.vector_rank is not None) and (chunk.keyword_rank is not None)
        boost = 0.1 if both else 0.0
        chunk.score = min(chunk.score + boost, 1.0)

    chunks.sort(key=lambda c: c.score, reverse=True)
    return chunks


def above_threshold(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Filter to chunks whose score meets RETRIEVAL_MIN_CONFIDENCE."""
    return [c for c in chunks if c.score >= settings.RETRIEVAL_MIN_CONFIDENCE]


def extract_citations(chunks: list[RetrievedChunk], max_passage_chars: int = 300) -> list[Citation]:
    """
    Convert retrieved chunks into Citation objects.
    Passage is the first `max_passage_chars` chars of the chunk content.
    """
    return [
        Citation(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            document_title=c.document_title,
            passage=c.content[:max_passage_chars].rstrip() + (
                "…" if len(c.content) > max_passage_chars else ""
            ),
            chunk_index=c.chunk_index,
            score=c.score,
        )
        for c in chunks
    ]


def citations_to_dict(citations: list[Citation]) -> list[dict]:
    """Serialise citations for JSON / SSE payloads."""
    return [
        {
            "chunk_id": str(c.chunk_id),
            "document_id": str(c.document_id),
            "document_title": c.document_title,
            "passage": c.passage,
            "chunk_index": c.chunk_index,
            "score": round(c.score, 4),
        }
        for c in citations
    ]

