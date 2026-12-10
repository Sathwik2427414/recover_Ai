"""
Contact counters and progress scoring - SPEC.md section 5.

contact_count: number of distinct contacts for an issue (debounced by
  CONTACT_DEBOUNCE_MINUTES to avoid counting the same session multiple times).

progress_score: 0.0 means no progress; 1.0 means resolved.
  Determined by fingerprinting the last assistant reply.
  If the reply fingerprint is the same across two consecutive contacts →
  no progress (score stays 0 or decreases).
  If the issue status is 'resolved' → 1.0.
  Otherwise heuristic: if the reply changed, we give 0.5 (partial progress).
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import clock


def fingerprint_reply(content: str) -> str:
    """SHA-256 of normalized reply content (lowercase, stripped whitespace)."""
    normalized = " ".join(content.lower().split())
    return hashlib.sha256(normalized.encode()).hexdigest()


async def get_contact_count(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
) -> int:
    """Return the current contact_count from the issues table."""
    row = (await session.execute(
        text("SELECT contact_count FROM issues WHERE id = :id AND tenant_id = :tenant_id"),
        {"id": issue_id, "tenant_id": tenant_id},
    )).mappings().first()
    return int(row["contact_count"]) if row else 0


async def increment_contact_count(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
) -> int:
    """
    Increment contact_count if more than CONTACT_DEBOUNCE_MINUTES have passed
    since last_contact_at. Returns the new count.
    """
    debounce = settings.CONTACT_DEBOUNCE_MINUTES
    now = clock.now()

    row = (await session.execute(
        text("""
            SELECT contact_count, last_contact_at
            FROM issues
            WHERE id = :id AND tenant_id = :tenant_id
        """),
        {"id": issue_id, "tenant_id": tenant_id},
    )).mappings().first()

    if not row:
        return 0

    last_contact = row["last_contact_at"]
    should_increment = True
    if last_contact:
        elapsed_minutes = (now - last_contact).total_seconds() / 60
        if elapsed_minutes < debounce:
            should_increment = False

    if should_increment:
        await session.execute(
            text("""
                UPDATE issues
                SET contact_count = contact_count + 1,
                    last_contact_at = :now
                WHERE id = :id AND tenant_id = :tenant_id
            """),
            {"id": issue_id, "tenant_id": tenant_id, "now": now},
        )
        await session.commit()
        return int(row["contact_count"]) + 1

    return int(row["contact_count"])


async def compute_progress_score(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    new_reply_fingerprint: Optional[str] = None,
) -> float:
    """
    Compute progress score for an issue.
    - 'resolved' status → 1.0
    - If reply fingerprint unchanged from last → 0.0 (no progress)
    - If fingerprint changed → 0.5 (some progress)
    - New issue (no prior fingerprint) → 0.0
    """
    row = (await session.execute(
        text("""
            SELECT status, progress_score, last_reply_fingerprint
            FROM issues
            WHERE id = :id AND tenant_id = :tenant_id
        """),
        {"id": issue_id, "tenant_id": tenant_id},
    )).mappings().first()

    if not row:
        return 0.0

    if row["status"] == "resolved":
        return 1.0

    prior_fingerprint = row["last_reply_fingerprint"]

    if not prior_fingerprint or not new_reply_fingerprint:
        return 0.0

    if prior_fingerprint == new_reply_fingerprint:
        return 0.0  # Same reply → no progress

    return 0.5  # Reply changed → partial progress


async def update_issue_progress(
    *,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    issue_id: uuid.UUID,
    progress_score: float,
    reply_fingerprint: str,
) -> None:
    """Persist the new progress_score and reply fingerprint."""
    await session.execute(
        text("""
            UPDATE issues
            SET progress_score = :score,
                last_reply_fingerprint = :fp
            WHERE id = :id AND tenant_id = :tenant_id
        """),
        {
            "id": issue_id,
            "tenant_id": tenant_id,
            "score": progress_score,
            "fp": reply_fingerprint,
        },
    )
    await session.commit()

