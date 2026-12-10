"""
Mock business API router - SPEC.md section 8.5.
Mounted at /mock/v1. Requires X-Business-Key header.
Mutating calls require Idempotency-Key header.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.session import get_session
from app.errors import AppValidationError, NotFoundError
from app.mock_business.service import MockBusinessService

router = APIRouter(prefix="/mock", tags=["mock-business"])


def _check_api_key(x_business_key: str = Header(...)) -> None:
    if x_business_key != settings.BUSINESS_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid business API key")


# ------------------------------------------------------------------
# Orders
# ------------------------------------------------------------------

@router.get("/v1/orders/{order_id}")
async def get_order(
    order_id: str,
    email: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("get_order_status"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    order = await svc.get_order(order_id, email)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found or email does not match")
    return order


# ------------------------------------------------------------------
# Payments
# ------------------------------------------------------------------

@router.get("/v1/payments/{payment_id}")
async def get_payment(
    payment_id: str,
    email: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("get_payment_status"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    payment = await svc.get_payment(payment_id, email)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found or email does not match")
    return payment


@router.get("/v1/payments")
async def get_payment_by_order(
    order_id: str,
    email: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("get_payment_status"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    payment = await svc.get_payment_by_order(order_id, email)
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found for this order and email")
    return payment


# ------------------------------------------------------------------
# Tickets
# ------------------------------------------------------------------

class CreateTicketRequest(BaseModel):
    email: str
    subject: str
    category: str
    priority: str
    body: str
    linked_order_id: Optional[str] = None


@router.post("/v1/tickets")
async def create_ticket(
    body: CreateTicketRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("create_ticket"):
        raise HTTPException(status_code=503, detail="Ticket service temporarily unavailable")
    svc = MockBusinessService(session)
    ticket = await svc.create_ticket(
        email=body.email,
        subject=body.subject,
        category=body.category,
        priority=body.priority,
        body=body.body,
        linked_order_id=body.linked_order_id,
        idempotency_key=idempotency_key,
    )
    return ticket


@router.get("/v1/tickets/{ticket_id}")
async def get_ticket(
    ticket_id: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    svc = MockBusinessService(session)
    ticket = await svc.get_ticket(ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


# ------------------------------------------------------------------
# Refunds
# ------------------------------------------------------------------

class CreateRefundRequest(BaseModel):
    email: str
    order_id: str
    reason: str


@router.get("/v1/refunds/{refund_id}")
async def get_refund(
    refund_id: str,
    email: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("get_refund_status"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    refund = await svc.get_refund(refund_id, email)
    if not refund:
        raise HTTPException(status_code=404, detail="Refund not found or email does not match")
    return refund


@router.get("/v1/refunds")
async def get_refund_by_order(
    order_id: str,
    email: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("get_refund_status"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    refund = await svc.get_refund_by_order(order_id, email)
    if not refund:
        raise HTTPException(status_code=404, detail="Refund not found for this order and email")
    return refund


@router.post("/v1/refunds")
async def create_refund(
    body: CreateRefundRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("create_refund"):
        raise HTTPException(status_code=503, detail="Refund service temporarily unavailable")
    svc = MockBusinessService(session)
    try:
        return await svc.create_refund(body.email, body.order_id, body.reason, idempotency_key)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    except AppValidationError as exc:
        raise HTTPException(status_code=409, detail=exc.message) from exc


# ------------------------------------------------------------------
# Tracking
# ------------------------------------------------------------------

@router.get("/v1/orders/{order_id}/tracking")
async def get_tracking(
    order_id: str,
    email: str,
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("get_shipment_tracking"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    tracking = await svc.get_tracking(order_id, email)
    if not tracking:
        raise HTTPException(status_code=404, detail="Order not found or email does not match")
    return tracking


# ------------------------------------------------------------------
# Cancel order
# ------------------------------------------------------------------

class CancelOrderRequest(BaseModel):
    email: str
    reason: Optional[str] = None


@router.post("/v1/orders/{order_id}/cancel")
async def cancel_order(
    order_id: str,
    body: CancelOrderRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("cancel_order"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    try:
        return await svc.cancel_order(body.email, order_id, body.reason, idempotency_key)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    except AppValidationError as exc:
        raise HTTPException(status_code=409, detail=exc.message) from exc


# ------------------------------------------------------------------
# Update shipping address
# ------------------------------------------------------------------

class AddressRequest(BaseModel):
    email: str
    line1: str
    city: str
    state: str
    postal_code: str
    country: str = "IN"


@router.patch("/v1/orders/{order_id}/shipping-address")
async def update_shipping_address(
    order_id: str,
    body: AddressRequest,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: AsyncSession = Depends(get_session),
    _key: None = Depends(_check_api_key),
) -> dict:
    if MockBusinessService.should_fail("update_shipping_address"):
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    svc = MockBusinessService(session)
    address = {
        "line1": body.line1,
        "city": body.city,
        "state": body.state,
        "postal_code": body.postal_code,
        "country": body.country,
    }
    try:
        return await svc.update_shipping_address(body.email, order_id, address, idempotency_key)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    except AppValidationError as exc:
        raise HTTPException(status_code=409, detail=exc.message) from exc


# ------------------------------------------------------------------
# Admin / Demo controls (only when DEMO_MODE=true)
# ------------------------------------------------------------------

class AdvanceRequest(BaseModel):
    entity_type: str  # "order" or "payment"
    entity_id: str
    new_status: str


class FailRequest(BaseModel):
    tool: str
    count: int


@router.post("/admin/advance")
async def advance_status(
    body: AdvanceRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    if not settings.DEMO_MODE:
        raise HTTPException(status_code=403, detail="Demo mode is not enabled")
    svc = MockBusinessService(session)
    ok = await svc.advance_status(body.entity_type, body.entity_id, body.new_status)
    return {"ok": ok, "entity_id": body.entity_id, "new_status": body.new_status}


@router.post("/admin/fail")
async def inject_failure(body: FailRequest) -> dict:
    if not settings.DEMO_MODE:
        raise HTTPException(status_code=403, detail="Demo mode is not enabled")
    MockBusinessService.inject_failure(body.tool, body.count)
    return {"ok": True, "tool": body.tool, "count": body.count}

