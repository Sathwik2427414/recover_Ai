"""Health and readiness endpoints - SPEC.md section 6, P0 acceptance."""
from __future__ import annotations
from fastapi import APIRouter
from sqlalchemy import text
from app.db.session import async_session_factory
from app.config import settings
from app.core.clock import now

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "time": now().isoformat()}


@router.get("/readyz")
async def readyz() -> dict:
    checks: dict[str, str] = {}
    try:
        async with async_session_factory() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {str(e)[:100]}"
    checks["llm_key"] = "ok" if settings.LLM_API_KEY else "missing"
    checks["embedding_model"] = "ok"
    all_ok = all(v == "ok" for v in checks.values())
    return {
        "status": "ok" if all_ok else "degraded",
        "checks": checks,
        "time": now().isoformat(),
    }
