"""
Mock business API service - SPEC.md section 8.5.
Stores mock data in mock_biz schema. The Action agent calls these over HTTP.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import clock
from app.errors import AppValidationError, NotFoundError


def _fingerprint(data: dict) -> str:
    """SHA-256 of canonical status fields (no timestamps). SPEC.md section 9.5 rule 3."""
    canonical = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


_SEED_DIR = Path("/seed")
if not _SEED_DIR.exists():
    _SEED_DIR = Path(__file__).parent.parent.parent.parent / "seed"


def _load_json(name: str) -> list[dict]:
    path = _SEED_DIR / name
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


_DEMO_ORDERS: dict[str, dict[str, Any]] = {}
_DEMO_PAYMENTS: dict[str, dict[str, Any]] = {}
_DEMO_REFUNDS: dict[str, dict[str, Any]] = {}
_DEMO_TICKETS: dict[str, dict[str, Any]] = {}
_DEMO_MUTATIONS: dict[str, dict[str, Any]] = {}
_DEMO_LOADED = False


def _ensure_demo_biz_loaded() -> None:
    global _DEMO_LOADED
    if _DEMO_LOADED:
        return
    _DEMO_LOADED = True
    for o in _load_json("orders.json"):
        _DEMO_ORDERS[o["order_id"]] = dict(o)
    for p in _load_json("payments.json"):
        _DEMO_PAYMENTS[p["payment_id"]] = dict(p)
    for r in _load_json("refunds.json"):
        _DEMO_REFUNDS[r["refund_id"]] = dict(r)
    for t in _load_json("tickets.json"):
        _DEMO_TICKETS[t["ticket_id"]] = dict(t)


def _as_dt(value: Any) -> Optional[datetime]:
    if value is None or isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _as_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return default
    return value


def _now() -> datetime:
    return clock.now()


class MockBusinessService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # Internal order loader (DB or demo)
    # ------------------------------------------------------------------

    async def _load_order(self, order_id: str, email: str) -> Optional[dict]:
        from app.db.session import is_real_session_down, mark_db_down

        if not is_real_session_down(self._session):
            try:
                result = await self._session.execute(
                    text("""
                        SELECT order_id, customer_email, status, items, total,
                               placed_at, eta, carrier, tracking_id, shipping_address,
                               tracking_events, delivered_at, cancelled_at, cancel_reason
                        FROM mock_biz.orders
                        WHERE order_id = :order_id AND customer_email = :email
                    """),
                    {"order_id": order_id, "email": email},
                )
                row = result.mappings().first()
                if not row:
                    return None
                return dict(row)
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        if settings.DEMO_MODE:
            _ensure_demo_biz_loaded()
            o = _DEMO_ORDERS.get(order_id)
            if o and o.get("customer_email") == email:
                return dict(o)
        return None

    async def _load_payment_by_order(self, order_id: str, email: str) -> Optional[dict]:
        from app.db.session import is_real_session_down, mark_db_down

        if not is_real_session_down(self._session):
            try:
                result = await self._session.execute(
                    text("""
                        SELECT payment_id, order_id, customer_email, amount, status,
                               method, gateway_ref, refunded_amount, updated_at
                        FROM mock_biz.payments
                        WHERE order_id = :order_id AND customer_email = :email
                        ORDER BY CASE status WHEN 'captured' THEN 0 WHEN 'refund_pending' THEN 1 ELSE 2 END
                        LIMIT 1
                    """),
                    {"order_id": order_id, "email": email},
                )
                row = result.mappings().first()
                return dict(row) if row else None
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        if settings.DEMO_MODE:
            _ensure_demo_biz_loaded()
            for p in _DEMO_PAYMENTS.values():
                if p.get("order_id") == order_id and p.get("customer_email") == email:
                    return dict(p)
        return None

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    async def get_order(self, order_id: str, email: str) -> Optional[dict]:
        d = await self._load_order(order_id, email)
        if not d:
            return None
        events = _as_json(d.get("tracking_events"), [])
        d["tracking_events"] = list(events)[-settings.TRACKING_EVENTS_LIMIT:]
        d["shipping_address"] = _as_json(d.get("shipping_address"), {})
        d["fingerprint"] = _fingerprint({
            "status": d["status"],
            "eta": str(d.get("eta")),
            "tracking_id": d.get("tracking_id"),
        })
        return d

    async def get_tracking(self, order_id: str, email: str) -> Optional[dict]:
        order = await self.get_order(order_id, email)
        if not order:
            return None
        return {
            "order_id": order["order_id"],
            "status": order["status"],
            "carrier": order.get("carrier"),
            "tracking_id": order.get("tracking_id"),
            "eta": order.get("eta"),
            "delivered_at": order.get("delivered_at"),
            "events": order.get("tracking_events") or [],
        }

    # ------------------------------------------------------------------
    # Payments
    # ------------------------------------------------------------------

    async def get_payment(self, payment_id: str, email: str) -> Optional[dict]:
        from app.db.session import is_real_session_down, mark_db_down

        d: Optional[dict] = None
        if not is_real_session_down(self._session):
            try:
                result = await self._session.execute(
                    text("""
                        SELECT payment_id, order_id, customer_email, amount, status,
                               method, gateway_ref, refunded_amount, updated_at
                        FROM mock_biz.payments
                        WHERE payment_id = :payment_id AND customer_email = :email
                    """),
                    {"payment_id": payment_id, "email": email},
                )
                row = result.mappings().first()
                if not row:
                    return None
                d = dict(row)
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        if d is None and settings.DEMO_MODE:
            _ensure_demo_biz_loaded()
            p = _DEMO_PAYMENTS.get(payment_id)
            if not p or p.get("customer_email") != email:
                return None
            d = dict(p)

        if not d:
            return None
        d["fingerprint"] = _fingerprint({"status": d["status"], "amount": str(d["amount"])})
        return d

    async def get_payment_by_order(self, order_id: str, email: str) -> Optional[dict]:
        d = await self._load_payment_by_order(order_id, email)
        if not d:
            return None
        d["fingerprint"] = _fingerprint({"status": d["status"], "amount": str(d["amount"])})
        return d

    # ------------------------------------------------------------------
    # Refunds
    # ------------------------------------------------------------------

    async def get_refund(self, refund_id: str, email: str) -> Optional[dict]:
        from app.db.session import is_real_session_down, mark_db_down

        if not is_real_session_down(self._session):
            try:
                result = await self._session.execute(
                    text("SELECT * FROM mock_biz.refunds WHERE refund_id = :id AND customer_email = :email"),
                    {"id": refund_id, "email": email},
                )
                row = result.mappings().first()
                if row:
                    return self._refund_row(dict(row))
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        if settings.DEMO_MODE:
            _ensure_demo_biz_loaded()
            r = _DEMO_REFUNDS.get(refund_id)
            if r and r.get("customer_email") == email:
                return self._refund_row(dict(r))
        return None

    async def get_refund_by_order(self, order_id: str, email: str) -> Optional[dict]:
        from app.db.session import is_real_session_down, mark_db_down

        if not is_real_session_down(self._session):
            try:
                result = await self._session.execute(
                    text("""
                        SELECT * FROM mock_biz.refunds
                        WHERE order_id = :oid AND customer_email = :email
                        ORDER BY requested_at DESC LIMIT 1
                    """),
                    {"oid": order_id, "email": email},
                )
                row = result.mappings().first()
                if row:
                    return self._refund_row(dict(row))
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        if settings.DEMO_MODE:
            _ensure_demo_biz_loaded()
            matches = [r for r in _DEMO_REFUNDS.values()
                       if r.get("order_id") == order_id and r.get("customer_email") == email]
            if matches:
                return self._refund_row(dict(matches[-1]))
        return None

    @staticmethod
    def _refund_row(d: dict) -> dict:
        return {
            "refund_id": d["refund_id"],
            "order_id": d["order_id"],
            "payment_id": d["payment_id"],
            "amount": d["amount"],
            "status": d["status"],
            "reason": d.get("reason"),
            "method": d.get("method"),
            "requested_at": d.get("requested_at"),
            "updated_at": d.get("updated_at"),
            "eta_date": d.get("eta_date"),
        }

    async def create_refund(self, email: str, order_id: str, reason: str, idempotency_key: str) -> dict:
        from app.db.session import is_real_session_down, mark_db_down

        order = await self._load_order(order_id, email)
        if not order:
            raise NotFoundError("Order not found or email does not match")

        existing = await self.get_refund_by_order(order_id, email)
        if existing:
            return {**existing, "existing": True}

        now = _now()
        if order["status"] not in ("delivered", "return_requested", "returned"):
            raise AppValidationError("Order is not eligible for a refund yet")
        delivered_at = _as_dt(order.get("delivered_at"))
        if delivered_at and now - delivered_at > timedelta(days=settings.REFUND_WINDOW_DAYS):
            raise AppValidationError(
                f"Refund window of {settings.REFUND_WINDOW_DAYS} days has passed"
            )

        payment = await self._load_payment_by_order(order_id, email)
        if not payment:
            raise AppValidationError("No captured payment found for this order")

        amount = order["total"]
        requires_approval = float(amount) > settings.AUTO_REFUND_MAX_AMOUNT
        status = "requested" if requires_approval else "approved"
        eta = (now + timedelta(days=settings.REFUND_PROCESSING_DAYS)).date().isoformat()

        if not is_real_session_down(self._session):
            try:
                count_result = await self._session.execute(text("SELECT COUNT(*) FROM mock_biz.refunds"))
                refund_id = f"RFD-{1001 + (count_result.scalar() or 0)}"
                await self._session.execute(
                    text("""
                        INSERT INTO mock_biz.refunds
                            (refund_id, payment_id, order_id, customer_email, amount, status,
                             reason, method, eta_date, idempotency_key)
                        VALUES
                            (:refund_id, :payment_id, :order_id, :email, :amount, :status,
                             :reason, :method, :eta_date, :key)
                    """),
                    {
                        "refund_id": refund_id,
                        "payment_id": payment["payment_id"],
                        "order_id": order_id,
                        "email": email,
                        "amount": amount,
                        "status": status,
                        "reason": reason,
                        "method": payment.get("method"),
                        "eta_date": date.fromisoformat(eta),
                        "key": idempotency_key,
                    },
                )
                await self._session.execute(
                    text("UPDATE mock_biz.payments SET status = 'refund_pending', updated_at = :now WHERE payment_id = :id"),
                    {"now": now, "id": payment["payment_id"]},
                )
                await self._session.commit()
                return {
                    "refund_id": refund_id,
                    "order_id": order_id,
                    "payment_id": payment["payment_id"],
                    "amount": amount,
                    "status": status,
                    "reason": reason,
                    "method": payment.get("method"),
                    "eta_date": eta,
                    "requires_approval": requires_approval,
                }
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        _ensure_demo_biz_loaded()
        refund_id = f"RFD-{1001 + len(_DEMO_REFUNDS)}"
        refund = {
            "refund_id": refund_id,
            "order_id": order_id,
            "payment_id": payment["payment_id"],
            "customer_email": email,
            "amount": amount,
            "status": status,
            "reason": reason,
            "method": payment.get("method"),
            "requested_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "eta_date": eta,
            "idempotency_key": idempotency_key,
        }
        _DEMO_REFUNDS[refund_id] = refund
        if payment["payment_id"] in _DEMO_PAYMENTS:
            _DEMO_PAYMENTS[payment["payment_id"]]["status"] = "refund_pending"
        return {**self._refund_row(refund), "requires_approval": requires_approval}

    # ------------------------------------------------------------------
    # Cancel order
    # ------------------------------------------------------------------

    async def cancel_order(self, email: str, order_id: str, reason: Optional[str], idempotency_key: str) -> dict:
        from app.db.session import is_real_session_down, mark_db_down

        if idempotency_key in _DEMO_MUTATIONS:
            return dict(_DEMO_MUTATIONS[idempotency_key])

        order = await self._load_order(order_id, email)
        if not order:
            raise NotFoundError("Order not found or email does not match")
        if order["status"] not in ("confirmed", "processing"):
            raise AppValidationError("Order has already shipped and can no longer be cancelled")

        now = _now()
        placed_at = _as_dt(order.get("placed_at"))
        if placed_at and now - placed_at > timedelta(hours=settings.CANCEL_WINDOW_HOURS):
            raise AppValidationError(
                f"Orders can only be cancelled within {settings.CANCEL_WINDOW_HOURS} hours of placing"
            )

        if not is_real_session_down(self._session):
            try:
                await self._session.execute(
                    text("""
                        UPDATE mock_biz.orders
                        SET status = 'cancelled', cancelled_at = :now, cancel_reason = :reason
                        WHERE order_id = :oid AND customer_email = :email
                    """),
                    {"now": now, "reason": reason or "Customer request", "oid": order_id, "email": email},
                )
                await self._session.execute(
                    text("""
                        UPDATE mock_biz.payments SET status = 'refund_pending', updated_at = :now
                        WHERE order_id = :oid AND customer_email = :email AND status = 'captured'
                    """),
                    {"now": now, "oid": order_id, "email": email},
                )
                await self._session.commit()
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        result = {
            "order_id": order_id,
            "status": "cancelled",
            "cancelled": True,
            "cancel_reason": reason or "Customer request",
            "cancelled_at": now.isoformat(),
        }
        _ensure_demo_biz_loaded()
        if order_id in _DEMO_ORDERS:
            _DEMO_ORDERS[order_id].update({
                "status": "cancelled",
                "cancelled_at": now.isoformat(),
                "cancel_reason": reason or "Customer request",
            })
        _DEMO_MUTATIONS[idempotency_key] = result
        return dict(result)

    # ------------------------------------------------------------------
    # Update shipping address
    # ------------------------------------------------------------------

    async def update_shipping_address(
        self, email: str, order_id: str, address: dict, idempotency_key: str
    ) -> dict:
        from app.db.session import is_real_session_down, mark_db_down

        if idempotency_key in _DEMO_MUTATIONS:
            return dict(_DEMO_MUTATIONS[idempotency_key])

        order = await self._load_order(order_id, email)
        if not order:
            raise NotFoundError("Order not found or email does not match")
        if order["status"] not in ("confirmed", "processing"):
            raise AppValidationError("Address can only be changed before the order ships")

        now = _now()
        placed_at = _as_dt(order.get("placed_at"))
        if placed_at and now - placed_at > timedelta(hours=settings.ADDRESS_CHANGE_WINDOW_HOURS):
            raise AppValidationError(
                f"Address can only be changed within {settings.ADDRESS_CHANGE_WINDOW_HOURS} hours of placing"
            )

        if not is_real_session_down(self._session):
            try:
                await self._session.execute(
                    text("""
                        UPDATE mock_biz.orders
                        SET shipping_address = CAST(:address AS jsonb)
                        WHERE order_id = :oid AND customer_email = :email
                    """),
                    {"address": json.dumps(address), "oid": order_id, "email": email},
                )
                await self._session.commit()
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        result = {
            "order_id": order_id,
            "status": order["status"],
            "address_updated": True,
            "shipping_address": address,
        }
        _ensure_demo_biz_loaded()
        if order_id in _DEMO_ORDERS:
            _DEMO_ORDERS[order_id]["shipping_address"] = address
        _DEMO_MUTATIONS[idempotency_key] = result
        return dict(result)

    # ------------------------------------------------------------------
    # Tickets
    # ------------------------------------------------------------------

    async def create_ticket(
        self,
        email: str,
        subject: str,
        category: str,
        priority: str,
        body: str,
        linked_order_id: Optional[str],
        idempotency_key: str,
    ) -> dict:
        from app.db.session import is_real_session_down, mark_db_down

        if not is_real_session_down(self._session):
            try:
                existing = await self._session.execute(
                    text("SELECT ticket_id, subject, category, priority, status, created_at FROM mock_biz.tickets WHERE idempotency_key = :key"),
                    {"key": idempotency_key},
                )
                row = existing.mappings().first()
                if row:
                    return dict(row)

                count_result = await self._session.execute(text("SELECT COUNT(*) FROM mock_biz.tickets"))
                count = count_result.scalar() or 0
                ticket_id = f"TCK-{1001 + count}"

                await self._session.execute(
                    text("""
                        INSERT INTO mock_biz.tickets
                            (ticket_id, customer_email, subject, category, priority, body, linked_order_id, idempotency_key)
                        VALUES
                            (:ticket_id, :email, :subject, :category, :priority, :body, :linked_order_id, :idempotency_key)
                    """),
                    {
                        "ticket_id": ticket_id,
                        "email": email,
                        "subject": subject,
                        "category": category,
                        "priority": priority,
                        "body": body,
                        "linked_order_id": linked_order_id,
                        "idempotency_key": idempotency_key,
                    },
                )
                await self._session.commit()

                result = await self._session.execute(
                    text("SELECT ticket_id, subject, category, priority, status, created_at FROM mock_biz.tickets WHERE ticket_id = :id"),
                    {"id": ticket_id},
                )
                return dict(result.mappings().first())
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        _ensure_demo_biz_loaded()
        for t in _DEMO_TICKETS.values():
            if t.get("idempotency_key") == idempotency_key:
                return dict(t)
        ticket_id = f"TCK-{1001 + len(_DEMO_TICKETS)}"
        ticket = {
            "ticket_id": ticket_id,
            "customer_email": email,
            "subject": subject,
            "category": category,
            "priority": priority,
            "body": body,
            "status": "open",
            "linked_order_id": linked_order_id,
            "idempotency_key": idempotency_key,
            "created_at": clock.now().isoformat(),
        }
        _DEMO_TICKETS[ticket_id] = ticket
        return dict(ticket)

    async def get_ticket(self, ticket_id: str) -> Optional[dict]:
        from app.db.session import is_real_session_down, mark_db_down

        if not is_real_session_down(self._session):
            try:
                result = await self._session.execute(
                    text("SELECT ticket_id, customer_email, subject, category, priority, status, created_at FROM mock_biz.tickets WHERE ticket_id = :id"),
                    {"id": ticket_id},
                )
                row = result.mappings().first()
                return dict(row) if row else None
            except Exception:
                mark_db_down(self._session)
                if not settings.DEMO_MODE:
                    raise

        _ensure_demo_biz_loaded()
        t = _DEMO_TICKETS.get(ticket_id)
        return dict(t) if t else None

    # ------------------------------------------------------------------
    # Admin / Demo controls
    # ------------------------------------------------------------------

    async def advance_status(self, entity_type: str, entity_id: str, new_status: str) -> bool:
        """Demo control: advance order or payment to a new status."""
        try:
            if entity_type == "order":
                result = await self._session.execute(
                    text("UPDATE mock_biz.orders SET status = :status WHERE order_id = :id"),
                    {"status": new_status, "id": entity_id},
                )
            elif entity_type == "payment":
                result = await self._session.execute(
                    text("UPDATE mock_biz.payments SET status = :status, updated_at = :now WHERE payment_id = :id"),
                    {"status": new_status, "id": entity_id, "now": clock.now()},
                )
            else:
                return False
            await self._session.commit()
            return result.rowcount > 0
        except Exception:
            if not settings.DEMO_MODE:
                raise
            _ensure_demo_biz_loaded()
            if entity_type == "order" and entity_id in _DEMO_ORDERS:
                _DEMO_ORDERS[entity_id]["status"] = new_status
                return True
            if entity_type == "payment" and entity_id in _DEMO_PAYMENTS:
                _DEMO_PAYMENTS[entity_id]["status"] = new_status
                _DEMO_PAYMENTS[entity_id]["updated_at"] = clock.now().isoformat()
                return True
            return False

    # ------------------------------------------------------------------
    # Failure injection state (in-memory for MVP)
    # ------------------------------------------------------------------
    _failures: dict[str, int] = {}

    @classmethod
    def inject_failure(cls, tool: str, count: int) -> None:
        cls._failures[tool] = count

    @classmethod
    def should_fail(cls, tool: str) -> bool:
        if cls._failures.get(tool, 0) > 0:
            cls._failures[tool] -= 1
            return True
        return False
