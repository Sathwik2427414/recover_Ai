"""
Retention job - SPEC.md section 6.
Deletes conversations (and cascaded messages) older than RETENTION_DAYS.
Runs on a daily schedule via APScheduler.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import text

from app.config import settings
from app.core import clock
from app.db.session import async_session_factory

logger = logging.getLogger(__name__)


async def run_retention_sweep() -> None:
    """
    Delete conversations older than RETENTION_DAYS.
    Cascades to messages (FK ON DELETE CASCADE in schema).
    """
    cutoff = clock.now() - timedelta(days=settings.RETENTION_DAYS)
    logger.info("Retention sweep: deleting conversations created before %s", cutoff.isoformat())

    async with async_session_factory() as session:
        result = await session.execute(
            text("""
                DELETE FROM conversations
                WHERE created_at < :cutoff
                RETURNING id
            """),
            {"cutoff": cutoff},
        )
        deleted = result.rowcount
        await session.commit()

    logger.info("Retention sweep complete: %d conversations deleted", deleted)

