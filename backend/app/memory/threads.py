"""
Thread loader - SPEC.md section 5.
Loads the prior conversation thread for a matched issue.
Respects THREAD_FULL_LOAD_MAX_TOKENS from config.
Approximate token count: 1 token ≈ 4 chars (conservative).
"""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

# Approximate chars per token for budget calculation
_CHARS_PER_TOKEN = 4


async def load_prior_thread(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    issue_id: uuid.UUID,
) -> list[dict]:
    """
    Load the most recent messages from conversations linked to this issue.
    Returns a list of message dicts (role, content, created_at) newest-first
    up to THREAD_FULL_LOAD_MAX_TOKENS characters of combined content.
    """
    max_chars = settings.THREAD_FULL_LOAD_MAX_TOKENS * _CHARS_PER_TOKEN

    # Get conversations linked to this issue (via case_events or direct issue ref)
    q = text("""
        SELECT m.role, m.content, m.created_at, m.seq
        FROM messages m
        JOIN conversations c ON c.id = m.conversation_id
        JOIN case_events ce ON (ce.payload->>'conversation_id') = c.id::text
        WHERE c.tenant_id = :tenant_id
          AND c.customer_id = :customer_id
          AND ce.issue_id = :issue_id
          AND m.role IN ('customer', 'assistant')
        ORDER BY m.created_at DESC, m.seq DESC
        LIMIT 100
    """)
    rows = (await session.execute(q, {
        "tenant_id": tenant_id,
        "customer_id": customer_id,
        "issue_id": issue_id,
    })).mappings().all()

    thread: list[dict] = []
    total_chars = 0
    for row in rows:
        content = row["content"] or ""
        if total_chars + len(content) > max_chars:
            break
        thread.append({
            "role": row["role"],
            "content": content,
            "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        })
        total_chars += len(content)

    # Return in chronological order
    return list(reversed(thread))

