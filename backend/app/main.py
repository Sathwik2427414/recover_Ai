"""
ResolveAI FastAPI application entry point.
SPEC.md sections 3.1, 15.6
"""
from __future__ import annotations
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import settings
from app.errors import ResolveAIError, resolveai_error_handler, generic_error_handler
from app.logging import configure_logging, get_logger
from app.api.health import router as health_router

configure_logging()
logger = get_logger(__name__)


def _start_scheduler():
    """Start APScheduler with SLA sweeper and retention jobs."""
    try:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from app.jobs.sla_sweeper import run_sla_sweep
        from app.jobs.retention import run_retention_sweep

        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            run_sla_sweep,
            "interval",
            minutes=settings.SLA_SWEEP_MINUTES,
            id="sla_sweep",
            replace_existing=True,
        )
        scheduler.add_job(
            run_retention_sweep,
            "cron",
            hour=3,
            minute=0,
            id="retention_sweep",
            replace_existing=True,
        )
        scheduler.start()
        logger.info("scheduler_started", sweep_minutes=settings.SLA_SWEEP_MINUTES)
        return scheduler
    except ImportError:
        logger.warning("apscheduler_not_installed; background jobs disabled")
        return None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("resolveai_starting", demo_mode=settings.DEMO_MODE)
    if settings.DEMO_MODE:
        from app.db.session import probe_db_startup
        db_ok = await probe_db_startup()
        if not db_ok:
            logger.warning("postgres_unavailable_demo_fallback_active")
    scheduler = _start_scheduler()
    logger.info("resolveai_started")
    yield
    logger.info("resolveai_stopping")
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="ResolveAI",
    description="AI customer-support assistant for e-commerce",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def trace_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Attach a trace ID to every request and response - SPEC.md section 17."""
    trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
    request.state.trace_id = trace_id
    response = await call_next(request)
    response.headers["X-Trace-Id"] = trace_id
    return response


@app.middleware("http")
async def csrf_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    """
    CSRF protection: mutating requests must include X-Requested-With: resolveai
    SPEC.md section 15.2
    """
    exempt_prefixes = ("/mock/admin", "/healthz", "/readyz", "/docs", "/openapi", "/redoc")
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not any(request.url.path.startswith(p) for p in exempt_prefixes):
            if request.headers.get("X-Requested-With") != "resolveai":
                trace_id = getattr(request.state, "trace_id", "")
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "forbidden",
                            "message": "CSRF check failed.",
                            "trace_id": trace_id,
                        }
                    },
                )
    return await call_next(request)


app.add_exception_handler(ResolveAIError, resolveai_error_handler)  # type: ignore[arg-type]
app.add_exception_handler(Exception, generic_error_handler)  # type: ignore[arg-type]

app.include_router(health_router)

from app.mock_business.router import router as mock_router  # noqa: E402
from app.api.auth import router as auth_router  # noqa: E402
from app.api.chat import router as chat_router  # noqa: E402
from app.api.staff import router as staff_router  # noqa: E402
from app.api.issues import router as issues_router  # noqa: E402
from app.api.kb import router as kb_router  # noqa: E402
from app.api.admin import router as admin_router  # noqa: E402

app.include_router(mock_router)
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(staff_router)
app.include_router(issues_router)
app.include_router(kb_router)
app.include_router(admin_router)
