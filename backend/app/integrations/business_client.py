"""
Integration client for the business API - SPEC.md section 9.5.
The Action agent calls these; they go over HTTP to /mock/v1 even in dev,
so the boundary is real and replacing mocks only changes a base URL.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime
from typing import Optional

import httpx
from pydantic import BaseModel

from app.config import settings
from app.core.clock import now


# ---------------------------------------------------------------------------
# Result schema
# ---------------------------------------------------------------------------

class ToolResult(BaseModel):
    ok: bool
    tool_name: Optional[str] = None
    data: Optional[dict] = None
    error: Optional[str] = None
    fingerprint: Optional[str] = None
    action_id: uuid.UUID = uuid.uuid4()


# ---------------------------------------------------------------------------
# Fingerprint helper - SPEC.md section 9.5 rule 3
# ---------------------------------------------------------------------------

def _fingerprint(fields: dict) -> str:
    """SHA-256 of canonical status fields (no timestamps)."""
    canonical = json.dumps(fields, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Business Client
# ---------------------------------------------------------------------------

class BusinessClient:
    """
    HTTP client wrapping the mock (or real) business API.
    - 5 s timeout, one retry on 5xx
    - Every call returns ToolResult with a real action_id
    """

    def __init__(self) -> None:
        self._headers = {
            "X-Business-Key": settings.BUSINESS_API_KEY,
            "Content-Type": "application/json",
        }
        self._timeout = httpx.Timeout(5.0)

    def _url(self, path: str) -> str:
        base = settings.BUSINESS_API_BASE_URL.rstrip("/")
        clean = path.lstrip("/")
        if base.endswith("/v1") and clean.startswith("v1/"):
            clean = clean[3:]
        return f"{base}/{clean}"

    async def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        url = self._url(path)
        async with httpx.AsyncClient(timeout=self._timeout, trust_env=False) as client:
            resp = await client.get(url, params=params, headers=self._headers)
            if resp.status_code >= 500:
                resp = await client.get(url, params=params, headers=self._headers)
        return resp

    async def _post(self, path: str, body: dict, idempotency_key: str) -> httpx.Response:
        url = self._url(path)
        async with httpx.AsyncClient(timeout=self._timeout, trust_env=False) as client:
            resp = await client.post(
                url,
                json=body,
                headers={**self._headers, "Idempotency-Key": idempotency_key},
            )
            if resp.status_code >= 500:
                resp = await client.post(
                    url,
                    json=body,
                    headers={**self._headers, "Idempotency-Key": idempotency_key},
                )
        return resp

    async def _patch(self, path: str, body: dict, idempotency_key: str) -> httpx.Response:
        url = self._url(path)
        async with httpx.AsyncClient(timeout=self._timeout, trust_env=False) as client:
            resp = await client.patch(
                url,
                json=body,
                headers={**self._headers, "Idempotency-Key": idempotency_key},
            )
            if resp.status_code >= 500:
                resp = await client.patch(
                    url,
                    json=body,
                    headers={**self._headers, "Idempotency-Key": idempotency_key},
                )
        return resp

    # ------------------------------------------------------------------
    # get_order_status
    # ------------------------------------------------------------------

    async def get_order_status(self, order_id: str, customer_email: str) -> ToolResult:
        action_id = uuid.uuid4()
        try:
            resp = await self._get(f"/v1/orders/{order_id}", params={"email": customer_email})
            if resp.status_code == 200:
                data = resp.json()
                fp = _fingerprint({
                    "status": data.get("status"),
                    "eta": data.get("eta"),
                    "tracking_id": data.get("tracking_id"),
                })
                return ToolResult(ok=True, data=data, fingerprint=fp, action_id=action_id)
            elif resp.status_code == 404:
                return ToolResult(ok=False, error="Order not found", action_id=action_id)
            else:
                return ToolResult(ok=False, error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # get_payment_status
    # ------------------------------------------------------------------

    async def get_payment_status(
        self,
        customer_email: str,
        payment_id: Optional[str] = None,
        order_id: Optional[str] = None,
    ) -> ToolResult:
        action_id = uuid.uuid4()
        try:
            if payment_id:
                resp = await self._get(f"/v1/payments/{payment_id}", params={"email": customer_email})
            elif order_id:
                resp = await self._get("/v1/payments", params={"order_id": order_id, "email": customer_email})
            else:
                return ToolResult(ok=False, error="Must provide payment_id or order_id", action_id=action_id)

            if resp.status_code == 200:
                data = resp.json()
                fp = _fingerprint({"status": data.get("status"), "amount": str(data.get("amount"))})
                return ToolResult(ok=True, data=data, fingerprint=fp, action_id=action_id)
            elif resp.status_code == 404:
                return ToolResult(ok=False, error="Payment not found", action_id=action_id)
            else:
                return ToolResult(ok=False, error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # create_ticket
    # ------------------------------------------------------------------

    async def create_ticket(
        self,
        customer_email: str,
        subject: str,
        category: str,
        priority: str,
        body: str,
        linked_order_id: Optional[str],
        idempotency_key: str,
    ) -> ToolResult:
        action_id = uuid.uuid4()
        payload = {
            "email": customer_email,
            "subject": subject,
            "category": category,
            "priority": priority,
            "body": body,
            "linked_order_id": linked_order_id,
        }
        try:
            resp = await self._post("/v1/tickets", payload, idempotency_key)
            if resp.status_code in (200, 201):
                ticket = resp.json()
                ticket_id = ticket.get("ticket_id")

                # Rule 4: read back the ticket to verify creation
                read_resp = await self._get(f"/v1/tickets/{ticket_id}")
                if read_resp.status_code == 200:
                    return ToolResult(ok=True, data=read_resp.json(), action_id=action_id)
                else:
                    return ToolResult(ok=False, error="Ticket created but read-back failed", action_id=action_id)
            elif resp.status_code == 503:
                return ToolResult(ok=False, error="Ticket service unavailable", action_id=action_id)
            else:
                return ToolResult(ok=False, error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # get_refund_status
    # ------------------------------------------------------------------

    async def get_refund_status(
        self,
        customer_email: str,
        refund_id: Optional[str] = None,
        order_id: Optional[str] = None,
    ) -> ToolResult:
        action_id = uuid.uuid4()
        try:
            if refund_id:
                resp = await self._get(f"/v1/refunds/{refund_id}", params={"email": customer_email})
            elif order_id:
                resp = await self._get("/v1/refunds", params={"order_id": order_id, "email": customer_email})
            else:
                return ToolResult(ok=False, tool_name="get_refund_status",
                                  error="Must provide refund_id or order_id", action_id=action_id)

            if resp.status_code == 200:
                data = resp.json()
                fp = _fingerprint({"status": data.get("status"), "amount": str(data.get("amount"))})
                return ToolResult(ok=True, tool_name="get_refund_status", data=data,
                                  fingerprint=fp, action_id=action_id)
            if resp.status_code == 404:
                return ToolResult(ok=False, tool_name="get_refund_status",
                                  error="Refund not found", action_id=action_id)
            return ToolResult(ok=False, tool_name="get_refund_status",
                              error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, tool_name="get_refund_status",
                              error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # get_shipment_tracking
    # ------------------------------------------------------------------

    async def get_shipment_tracking(self, order_id: str, customer_email: str) -> ToolResult:
        action_id = uuid.uuid4()
        try:
            resp = await self._get(f"/v1/orders/{order_id}/tracking", params={"email": customer_email})
            if resp.status_code == 200:
                return ToolResult(ok=True, tool_name="get_shipment_tracking",
                                  data=resp.json(), action_id=action_id)
            if resp.status_code == 404:
                return ToolResult(ok=False, tool_name="get_shipment_tracking",
                                  error="Order not found", action_id=action_id)
            return ToolResult(ok=False, tool_name="get_shipment_tracking",
                              error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, tool_name="get_shipment_tracking",
                              error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # create_refund
    # ------------------------------------------------------------------

    async def create_refund(
        self,
        customer_email: str,
        order_id: str,
        reason: str,
        idempotency_key: str,
    ) -> ToolResult:
        action_id = uuid.uuid4()
        payload = {"email": customer_email, "order_id": order_id, "reason": reason}
        try:
            resp = await self._post("/v1/refunds", payload, idempotency_key)
            if resp.status_code in (200, 201):
                return ToolResult(ok=True, tool_name="create_refund",
                                  data=resp.json(), action_id=action_id)
            if resp.status_code == 409:
                return ToolResult(ok=False, tool_name="create_refund",
                                  error="Refund requires human approval", action_id=action_id)
            return ToolResult(ok=False, tool_name="create_refund",
                              error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, tool_name="create_refund",
                              error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # cancel_order
    # ------------------------------------------------------------------

    async def cancel_order(
        self,
        customer_email: str,
        order_id: str,
        reason: Optional[str],
        idempotency_key: str,
    ) -> ToolResult:
        action_id = uuid.uuid4()
        payload = {"email": customer_email, "reason": reason}
        try:
            resp = await self._post(f"/v1/orders/{order_id}/cancel", payload, idempotency_key)
            if resp.status_code in (200, 201):
                return ToolResult(ok=True, tool_name="cancel_order",
                                  data=resp.json(), action_id=action_id)
            if resp.status_code == 409:
                return ToolResult(ok=False, tool_name="cancel_order",
                                  error="Order can no longer be cancelled", action_id=action_id)
            if resp.status_code == 404:
                return ToolResult(ok=False, tool_name="cancel_order",
                                  error="Order not found", action_id=action_id)
            return ToolResult(ok=False, tool_name="cancel_order",
                              error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, tool_name="cancel_order",
                              error=f"timeout: {e}", action_id=action_id)

    # ------------------------------------------------------------------
    # update_shipping_address
    # ------------------------------------------------------------------

    async def update_shipping_address(
        self,
        customer_email: str,
        order_id: str,
        address: dict,
        idempotency_key: str,
    ) -> ToolResult:
        action_id = uuid.uuid4()
        payload = {"email": customer_email, **address}
        try:
            resp = await self._patch(f"/v1/orders/{order_id}/shipping-address", payload, idempotency_key)
            if resp.status_code in (200, 201):
                return ToolResult(ok=True, tool_name="update_shipping_address",
                                  data=resp.json(), action_id=action_id)
            if resp.status_code == 409:
                return ToolResult(ok=False, tool_name="update_shipping_address",
                                  error="Address can no longer be changed", action_id=action_id)
            if resp.status_code == 404:
                return ToolResult(ok=False, tool_name="update_shipping_address",
                                  error="Order not found", action_id=action_id)
            return ToolResult(ok=False, tool_name="update_shipping_address",
                              error=f"Upstream error {resp.status_code}", action_id=action_id)
        except (httpx.TimeoutException, httpx.ConnectError) as e:
            return ToolResult(ok=False, tool_name="update_shipping_address",
                              error=f"timeout: {e}", action_id=action_id)


# Singleton for injection
business_client = BusinessClient()

