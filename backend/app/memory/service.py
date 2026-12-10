"""
Memory service - SPEC.md section 3.2 step 3.
Orchestrates entity extraction, issue matching, thread loading, and counters.
Populates AgentState.matched_issue_id, contact_count, progress_score, prior_thread.
"""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.config import settings
from app.core.embeddings import EmbeddingClient
from app.memory.entities import extract_entities
from app.memory.matching import find_matching_issue, MatchStatus
from app.memory.threads import load_prior_thread
from app.memory.counters import (
    get_contact_count,
    increment_contact_count,
    compute_progress_score,
    fingerprint_reply,
)


async def run_memory_service(
    state: AgentState,
    session: AsyncSession,
    embedding_client: EmbeddingClient,
) -> AgentState:
    """
    Main entry point. Mutates and returns state with memory fields populated.
    Called between input_guard and intent in the graph.
    """
    from app.db.session import is_real_session_down  # noqa: PLC0415

    if is_real_session_down(session):
        return state

    # Extract entities from redacted content
    entities = extract_entities(state.redacted_content)

    # Embed the message for semantic matching
    message_embedding = await embedding_client.embed_one(state.redacted_content)

    # Find matching issue
    match_result = await find_matching_issue(
        session=session,
        tenant_id=state.tenant_id,
        customer_id=state.customer_id,
        entities=entities,
        message_embedding=message_embedding,
        embedding_client=embedding_client,
    )

    if match_result.status == MatchStatus.NONE:
        # Create a new issue for this contact
        issue_id = await _create_issue(
            session=session,
            tenant_id=state.tenant_id,
            customer_id=state.customer_id,
            conversation_id=state.conversation_id,
            entities=entities,
            embedding=message_embedding,
            summary=state.redacted_content[:200],
        )
        state.matched_issue_id = issue_id
        state.contact_count = 1
        state.progress_score = 0.0
        state.prior_thread = []
        return state

    # Existing issue matched
    issue_id = match_result.issue_id
    state.matched_issue_id = issue_id

    # Increment contact count (debounced)
    state.contact_count = await increment_contact_count(
        session=session,
        tenant_id=state.tenant_id,
        issue_id=issue_id,
    )

    # Load prior thread
    state.prior_thread = await load_prior_thread(
        session=session,
        tenant_id=state.tenant_id,
        customer_id=state.customer_id,
        issue_id=issue_id,
    )

    # Progress score (computed after reply is generated — placeholder for now)
    state.progress_score = await compute_progress_score(
        session=session,
        tenant_id=state.tenant_id,
        issue_id=issue_id,
    )

    # Link conversation to issue via case_event
    await _ensure_case_event(
        session=session,
        tenant_id=state.tenant_id,
        customer_id=state.customer_id,
        conversation_id=state.conversation_id,
        issue_id=issue_id,
    )

    return state


async def post_reply_memory_update(
    state: AgentState,
    session: AsyncSession,
) -> None:
    """
    Called after the final reply is set.
    Updates progress score and reply fingerprint on the issue.
    """
    if not state.matched_issue_id:
        return
    from app.db.session import is_real_session_down  # noqa: PLC0415
    if is_real_session_down(session):
        return

    from app.memory.counters import update_issue_progress
    fp = fingerprint_reply(state.final_reply)
    new_score = await compute_progress_score(
        session=session,
        tenant_id=state.tenant_id,
        issue_id=state.matched_issue_id,
        new_reply_fingerprint=fp,
    )
    await update_issue_progress(
        session=session,
        tenant_id=state.tenant_id,
        issue_id=state.matched_issue_id,
        progress_score=new_score,
        reply_fingerprint=fp,
    )
    state.progress_score = new_score


async def _create_issue(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    conversation_id: uuid.UUID,
    entities: object,
    embedding: list[float],
    summary: str,
) -> uuid.UUID:
    """Create a new issue row and link the conversation via case_event."""
    import json
    from app.core import clock

    issue_id = uuid.uuid4()
    vec_literal = "[" + ",".join(str(x) for x in embedding) + "]"
    now = clock.now()

    await session.execute(
        text(f"""
            INSERT INTO issues
                (id, tenant_id, customer_id, status, summary,
                 summary_embedding, entities,
                 contact_count, progress_score, last_contact_at, first_seen_at, last_seen_at)
            VALUES
                (:id, :tenant_id, :customer_id, 'open', :summary,
                 '{vec_literal}'::vector, CAST(:entities AS jsonb),
                 1, 0.0, :now, :now, :now)
        """),
        {
            "id": issue_id,
            "tenant_id": tenant_id,
            "customer_id": customer_id,
            "summary": summary,
            "entities": json.dumps(entities.to_dict()),
            "now": now,
        },
    )
    await _ensure_case_event(
        session=session,
        tenant_id=tenant_id,
        customer_id=customer_id,
        conversation_id=conversation_id,
        issue_id=issue_id,
    )
    await session.commit()
    return issue_id


async def _ensure_case_event(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: Optional[uuid.UUID] = None,
    conversation_id: uuid.UUID,
    issue_id: uuid.UUID,
) -> None:
    """Link conversation to issue via case_events (insert if not exists)."""
    import json
    from app.core import clock

    # Check if already linked
    exists = (await session.execute(
        text("""
            SELECT 1 FROM case_events
            WHERE tenant_id = :tenant_id
              AND (payload->>'conversation_id') = :conv_id
              AND issue_id = :issue_id
              AND event_type = 'issue_linked'
            LIMIT 1
        """),
        {"tenant_id": tenant_id, "conv_id": str(conversation_id), "issue_id": issue_id},
    )).first()

    if not exists:
        await session.execute(
            text("""
                INSERT INTO case_events
                    (id, tenant_id, customer_id, issue_id, event_type, payload, created_at)
                VALUES
                    (:id, :tenant_id, :customer_id, :issue_id, 'issue_linked', CAST(:payload AS jsonb), :now)
            """),
            {
                "id": uuid.uuid4(),
                "tenant_id": tenant_id,
                "customer_id": customer_id,
                "issue_id": issue_id,
                "payload": json.dumps({"conversation_id": str(conversation_id)}),
                "now": clock.now(),
            },
        )
        await session.commit()

