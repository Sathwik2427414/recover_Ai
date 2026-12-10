"""Database session management."""
from __future__ import annotations

import time
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(
    str(settings.DATABASE_URL),
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    connect_args={"timeout": 1},
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)

# Short-circuit cooldown when Postgres is offline in DEMO_MODE so endpoints stay <5ms.
_db_down_until: float = 0.0


def mark_db_down(session: object = None, ttl_seconds: float = 15.0) -> None:
    global _db_down_until
    if not settings.DEMO_MODE:
        return
    if session is not None and not isinstance(session, AsyncSession):
        return
    _db_down_until = time.monotonic() + ttl_seconds


def is_real_session_down(session: object) -> bool:
    if not settings.DEMO_MODE:
        return False
    if not isinstance(session, AsyncSession):
        return False
    return time.monotonic() < _db_down_until


async def probe_db_startup() -> bool:
    """Fast startup connectivity check so DEMO_MODE skips connection timeouts immediately."""
    global _db_down_until
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        _db_down_until = 0.0
        return True
    except Exception:
        mark_db_down(ttl_seconds=15.0)
        return False


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
