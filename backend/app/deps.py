"""FastAPI shared dependencies - SPEC.md sections 8.1, 10.1."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Cookie, Depends, Header, Request
from jose import JWTError

from app.core.security import CUSTOMER_COOKIE, STAFF_COOKIE, decode_token
from app.db.session import AsyncSession, get_session
from app.errors import ForbiddenError, UnauthorizedError

# ---------------------------------------------------------------------------
# DB session
# ---------------------------------------------------------------------------
DbSession = Annotated[AsyncSession, Depends(get_session)]


# ---------------------------------------------------------------------------
# Trace ID
# ---------------------------------------------------------------------------
async def get_trace_id(request: Request) -> str:
    trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
    request.state.trace_id = trace_id
    return trace_id


TraceId = Annotated[str, Depends(get_trace_id)]


# ---------------------------------------------------------------------------
# Tenant resolution
# MVP: X-Tenant-Id header or fall back to the default demo tenant UUID.
# ---------------------------------------------------------------------------
_DEFAULT_TENANT = uuid.UUID("00000000-0000-0000-0000-000000000001")


async def get_tenant_id(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
) -> uuid.UUID:
    if x_tenant_id:
        try:
            return uuid.UUID(x_tenant_id)
        except ValueError:
            raise UnauthorizedError("Invalid X-Tenant-Id header")
    return _DEFAULT_TENANT


TenantId = Annotated[uuid.UUID, Depends(get_tenant_id)]


# ---------------------------------------------------------------------------
# Current customer (from httpOnly cookie)
# ---------------------------------------------------------------------------
async def get_current_customer(
    customer_token: str | None = Cookie(default=None, alias=CUSTOMER_COOKIE),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> dict:
    if not customer_token:
        raise UnauthorizedError("Customer authentication required")
    try:
        payload = decode_token(customer_token, "customer")
    except JWTError:
        raise UnauthorizedError("Invalid or expired session")
    if payload.get("tenant") != str(tenant_id):
        raise ForbiddenError("Tenant mismatch")
    return {
        "customer_id": uuid.UUID(payload["sub"]),
        "tenant_id": uuid.UUID(payload["tenant"]),
    }


CurrentCustomer = Annotated[dict, Depends(get_current_customer)]


# ---------------------------------------------------------------------------
# Current staff (from httpOnly cookie)
# ---------------------------------------------------------------------------
async def get_current_staff(
    staff_token: str | None = Cookie(default=None, alias=STAFF_COOKIE),
    tenant_id: uuid.UUID = Depends(get_tenant_id),
) -> dict:
    if not staff_token:
        raise UnauthorizedError("Staff authentication required")
    try:
        payload = decode_token(staff_token, "staff")
    except JWTError:
        raise UnauthorizedError("Invalid or expired staff session")
    if payload.get("tenant") != str(tenant_id):
        raise ForbiddenError("Tenant mismatch")
    return {
        "staff_id": uuid.UUID(payload["sub"]),
        "tenant_id": uuid.UUID(payload["tenant"]),
        "role": payload.get("role", "agent"),
    }


CurrentStaff = Annotated[dict, Depends(get_current_staff)]


# ---------------------------------------------------------------------------
# Role guard factory
# ---------------------------------------------------------------------------
def require_role(*allowed_roles: str):
    """Dependency factory: staff must have one of the allowed roles."""
    async def _guard(staff: dict = Depends(get_current_staff)) -> dict:
        if staff["role"] not in allowed_roles:
            raise ForbiddenError(
                f"Role '{staff['role']}' is not permitted. Required: {list(allowed_roles)}"
            )
        return staff
    return Depends(_guard)
