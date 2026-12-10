"""
Knowledge agent - SPEC.md section 3.2 steps 6, 8.
Performs hybrid retrieval and populates state.retrieved_chunks and
state.knowledge_confidence.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.core.embeddings import EmbeddingClient
from app.rag.citations import extract_citations, score_chunks, above_threshold
from app.rag.retrieval import HybridRetriever


async def run_knowledge_agent(
    state: AgentState,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    embedding_client: EmbeddingClient,
) -> AgentState:
    """
    Retrieve relevant KB chunks for the redacted query.
    Populates state.retrieved_chunks and state.knowledge_confidence.
    """
    retriever = HybridRetriever(session, tenant_id, embedding_client)
    raw_chunks = await retriever.retrieve(state.redacted_content)

    scored = score_chunks(raw_chunks)
    passing = above_threshold(scored)

    state.retrieved_chunks = extract_citations(passing)
    state.knowledge_confidence = passing[0].score if passing else 0.0
    return state

