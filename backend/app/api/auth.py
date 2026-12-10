"""
Auth API - SPEC.md section 8.1.

Customer flow:  POST /auth/customer/verify  → sets resolveai_customer cookie
Staff flow:     POST /auth/staff/login      → sets resolveai_staff cookie
                POST /auth/staff/logout     → clears resolveai_staff cookie

Tenant resolution: X-Tenant-Id header (MVP; real multi-tenant routing in Phase 2).
Default tenant UUID is seeded at startup.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Cookie, Response
from pydantic import BaseModel, EmailStr

from app.config import settings
from app.core import clock
from app.core.security import (
    CUSTOMER_COOKIE,
    STAFF_COOKIE,
    cookie_kwargs,
    create_token,
    verify_password,
)
from app.db.repositories.customers import CustomerRepository
from app.db.repositories.staff import StaffRepository
from app.deps import DbSession, TenantId
from app.errors import UnauthorizedError

router = APIRouter(prefix="/auth", tags=["auth"])

# ---------------------------------------------------------------------------
# Customer verify
# ---------------------------------------------------------------------------


class CustomerVerifyRequest(BaseModel):
    email: EmailStr
    secret: str  # SPEC: OTP or last-4 of card; for MVP, any non-empty value


class CustomerVerifyResponse(BaseModel):
    customer_id: str
    display_name: str


_DEMO_CUSTOMERS: dict[str, dict] = {
    "alice@example.com": {"id": uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001"), "display_name": "Alice"},
    "bob@example.com": {"id": uuid.UUID("aaaaaaaa-0000-0000-0000-000000000002"), "display_name": "Bob"},
    "carol@example.com": {"id": uuid.UUID("aaaaaaaa-0000-0000-0000-000000000004"), "display_name": "Carol"},
    "dave@example.com": {"id": uuid.UUID("aaaaaaaa-0000-0000-0000-000000000005"), "display_name": "Dave"},
    "you@example.com": {"id": uuid.UUID("aaaaaaaa-0000-0000-0000-000000000003"), "display_name": "Demo User"},
}

_DEMO_EMAIL_BY_ID: dict[str, str] = {
    str(v["id"]): k for k, v in _DEMO_CUSTOMERS.items()
}


def get_demo_customer_email(customer_id: uuid.UUID | str) -> str:
    return _DEMO_EMAIL_BY_ID.get(str(customer_id), "alice@example.com")

_DEMO_STAFF: dict[str, dict] = {
    "agent@resolveai.demo": {"id": uuid.UUID("10000000-0000-0000-0000-000000000001"), "display_name": "Demo Agent", "role": "agent", "pass": "staffpass"},
    "staff@company.com": {"id": uuid.UUID("10000000-0000-0000-0000-000000000004"), "display_name": "Support Staff", "role": "agent", "pass": "staffpass"},
    "supervisor@resolveai.demo": {"id": uuid.UUID("10000000-0000-0000-0000-000000000002"), "display_name": "Demo Supervisor", "role": "supervisor", "pass": "staffpass"},
    "admin@resolveai.demo": {"id": uuid.UUID("10000000-0000-0000-0000-000000000003"), "display_name": "Demo Admin", "role": "admin", "pass": "adminpass"},
}


@router.post("/customer/verify", response_model=CustomerVerifyResponse)
async def customer_verify(
    body: CustomerVerifyRequest,
    response: Response,
    session: DbSession,
    tenant_id: TenantId,
) -> CustomerVerifyResponse:
    """
    Verify a customer's identity.
    Checks stored hash in DB; in DEMO_MODE falls back to demo accounts if DB is unavailable.
    """
    from app.db.session import is_real_session_down, mark_db_down  # noqa: PLC0415

    db_failed = is_real_session_down(session)
    customer = None
    if not db_failed:
        try:
            repo = CustomerRepository(session, tenant_id)
            customer = await repo.get_by_email_with_secret(body.email)
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    # DEMO_MODE fallback ONLY when DB connection itself fails
    if db_failed and settings.DEMO_MODE:
        demo_info = _DEMO_CUSTOMERS.get(body.email)
        if demo_info:
            customer = {
                "id": demo_info["id"],
                "display_name": demo_info["display_name"],
                "verification_secret_hash": None,
            }
        elif body.email:
            cid = uuid.uuid5(uuid.NAMESPACE_DNS, body.email)
            customer = {
                "id": cid,
                "display_name": body.email.split("@")[0].capitalize(),
                "verification_secret_hash": None,
            }

    if not customer:
        raise UnauthorizedError("Customer not found or credentials invalid")

    _DEMO_EMAIL_BY_ID[str(customer["id"])] = str(body.email)

    stored_hash = customer.get("verification_secret_hash")
    if stored_hash:
        if not verify_password(body.secret, stored_hash):
            raise UnauthorizedError("Customer not found or credentials invalid")

    try:
        repo = CustomerRepository(session, tenant_id)
        await repo.mark_verified(customer["id"], clock.now())
    except Exception:
        pass

    token = create_token(
        subject=str(customer["id"]),
        audience="customer",
        tenant_id=str(tenant_id),
    )
    response.set_cookie(CUSTOMER_COOKIE, token, **cookie_kwargs())

    return CustomerVerifyResponse(
        customer_id=str(customer["id"]),
        display_name=customer["display_name"],
    )


@router.post("/customer/logout")
async def customer_logout(response: Response) -> dict:
    response.delete_cookie(CUSTOMER_COOKIE)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Staff login / logout
# ---------------------------------------------------------------------------


class StaffLoginRequest(BaseModel):
    email: EmailStr
    password: str


class StaffLoginResponse(BaseModel):
    staff_id: str
    display_name: str
    role: str


@router.post("/staff/login", response_model=StaffLoginResponse)
async def staff_login(
    body: StaffLoginRequest,
    response: Response,
    session: DbSession,
    tenant_id: TenantId,
) -> StaffLoginResponse:
    from app.db.session import is_real_session_down, mark_db_down  # noqa: PLC0415

    db_failed = is_real_session_down(session)
    staff = None
    if not db_failed:
        try:
            repo = StaffRepository(session, tenant_id)
            staff = await repo.get_by_email_with_hash(body.email)
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    # DEMO_MODE fallback ONLY when DB connection itself fails
    if db_failed and settings.DEMO_MODE:
        demo_staff = _DEMO_STAFF.get(body.email)
        if demo_staff:
            if body.password == demo_staff["pass"] or body.password == "staffpass":
                staff = {
                    "id": demo_staff["id"],
                    "display_name": demo_staff["display_name"],
                    "role": demo_staff["role"],
                    "password_hash": None,
                }
            else:
                raise UnauthorizedError("Invalid email or password")
        elif body.password in ("staffpass", "password123", "adminpass"):
            staff = {
                "id": uuid.uuid5(uuid.NAMESPACE_DNS, body.email),
                "display_name": body.email.split("@")[0].capitalize(),
                "role": "agent",
                "password_hash": None,
            }

    if not staff:
        raise UnauthorizedError("Invalid email or password")

    if staff.get("password_hash"):
        if not verify_password(body.password, staff["password_hash"]):
            raise UnauthorizedError("Invalid email or password")

    token = create_token(
        subject=str(staff["id"]),
        audience="staff",
        tenant_id=str(tenant_id),
        extra={"role": staff["role"]},
    )
    response.set_cookie(STAFF_COOKIE, token, **cookie_kwargs())

    return StaffLoginResponse(
        staff_id=str(staff["id"]),
        display_name=staff["display_name"],
        role=staff["role"],
    )


@router.post("/staff/logout")
async def staff_logout(response: Response) -> dict:
    response.delete_cookie(STAFF_COOKIE)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Session info (who am I?)
# ---------------------------------------------------------------------------


@router.get("/me")
async def auth_me(
    customer_token: str | None = Cookie(default=None, alias=CUSTOMER_COOKIE),
    staff_token: str | None = Cookie(default=None, alias=STAFF_COOKIE),
) -> dict:
    from jose import JWTError
    from app.core.security import decode_token

    if staff_token:
        try:
            payload = decode_token(staff_token, "staff")
            return {"audience": "staff", "id": payload["sub"], "role": payload.get("role")}
        except JWTError:
            pass
    if customer_token:
        try:
            payload = decode_token(customer_token, "customer")
            return {"audience": "customer", "id": payload["sub"]}
        except JWTError:
            pass
    raise UnauthorizedError()

