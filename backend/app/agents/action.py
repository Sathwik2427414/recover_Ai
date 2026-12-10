"""
Action agent - SPEC.md section 3.2 step 7.
Calls business tools through the integration client (HTTP, not direct).
Stores every call + result in the actions table.
Never invents IDs — only uses IDs from tool results.
"""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.core.llm import LLMClient
from app.db.repositories.actions import ActionRepository
from app.integrations.business_client import BusinessClient


SYSTEM_PROMPT = """You are an action planner for an e-commerce support system.
Given the customer intent and message, decide which tool (if any) to call.
Return a JSON object with:
- tool: one of get_order_status / get_payment_status / create_ticket / get_refund_status / get_shipment_tracking / create_refund / cancel_order / update_shipping_address / none
- order_id: the order ID mentioned (or null)
- payment_id: the payment ID mentioned (or null)
- refund_id: the refund ID mentioned (or null)
- reason: reason for a refund, cancellation, or ticket (or null)
- ticket_subject: short subject for a ticket (or null)
- ticket_category: one of shipping / payment / product / account / other (or null)
- ticket_priority: one of low / normal / high / urgent (or null)
- ticket_body: detailed description for the ticket (or null)
- address_line1, address_city, address_state, address_postal_code, address_country: new shipping address (or null)

Only call a tool if the customer explicitly needs it.
Never invent order, payment, or refund IDs. If no ID is mentioned, tool = none.
Only use cancel_order / update_shipping_address / create_refund when the customer clearly asks for it."""


class ActionPlan(BaseModel):
    tool: Literal[
        "get_order_status", "get_payment_status", "create_ticket",
        "get_refund_status", "get_shipment_tracking",
        "create_refund", "cancel_order", "update_shipping_address", "none",
    ] = "none"
    order_id: str | None = None
    payment_id: str | None = None
    refund_id: str | None = None
    reason: str | None = None
    ticket_subject: str | None = None
    ticket_category: str | None = Field(None, pattern=r"^(shipping|payment|product|account|other)$")
    ticket_priority: str | None = Field(None, pattern=r"^(low|normal|high|urgent)$")
    ticket_body: str | None = None
    address_line1: str | None = None
    address_city: str | None = None
    address_state: str | None = None
    address_postal_code: str | None = None
    address_country: str | None = None


async def run_action_agent(
    state: AgentState,
    llm: LLMClient,
    session: AsyncSession,
    client: BusinessClient,
    customer_email: str,
) -> AgentState:
    """
    Decide which tool to call, execute it via the integration client,
    and persist the result.
    """
    # Build the prompt from intent + message
    intent_str = ", ".join(state.intents)
    user_msg = (
        f"Customer intents: {intent_str}\n"
        f"Message: {state.redacted_content!r}\n"
        f"Urgency: {state.urgency}"
    )

    plan = await llm.complete(
        system=SYSTEM_PROMPT,
        user=user_msg,
        schema=ActionPlan,
    )

    if plan.tool == "none":
        return state

    action_repo = ActionRepository(session, state.tenant_id)

    if plan.tool == "get_order_status" and plan.order_id:
        result = await client.get_order_status(plan.order_id, customer_email)
        result.tool_name = "get_order_status"
        action_id = await _persist(action_repo, state, "get_order_status",
                                   {"order_id": plan.order_id}, result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "get_payment_status":
        result = await client.get_payment_status(
            customer_email,
            payment_id=plan.payment_id,
            order_id=plan.order_id,
        )
        result.tool_name = "get_payment_status"
        action_id = await _persist(action_repo, state, "get_payment_status",
                                   {"payment_id": plan.payment_id, "order_id": plan.order_id},
                                   result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "get_refund_status":
        result = await client.get_refund_status(
            customer_email,
            refund_id=plan.refund_id,
            order_id=plan.order_id,
        )
        result.tool_name = "get_refund_status"
        action_id = await _persist(action_repo, state, "get_refund_status",
                                   {"refund_id": plan.refund_id, "order_id": plan.order_id},
                                   result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "get_shipment_tracking" and plan.order_id:
        result = await client.get_shipment_tracking(plan.order_id, customer_email)
        result.tool_name = "get_shipment_tracking"
        action_id = await _persist(action_repo, state, "get_shipment_tracking",
                                   {"order_id": plan.order_id}, result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "create_refund" and plan.order_id:
        idem_key = f"{state.conversation_id}:{state.message_id}:refund"
        result = await client.create_refund(
            customer_email, plan.order_id,
            plan.reason or "Customer requested refund", idem_key,
        )
        result.tool_name = "create_refund"
        action_id = await _persist(action_repo, state, "create_refund",
                                   {"order_id": plan.order_id, "reason": plan.reason}, result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "cancel_order" and plan.order_id:
        idem_key = f"{state.conversation_id}:{state.message_id}:cancel"
        result = await client.cancel_order(
            customer_email, plan.order_id, plan.reason, idem_key,
        )
        result.tool_name = "cancel_order"
        action_id = await _persist(action_repo, state, "cancel_order",
                                   {"order_id": plan.order_id, "reason": plan.reason}, result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "update_shipping_address" and plan.order_id:
        idem_key = f"{state.conversation_id}:{state.message_id}:address"
        address = {
            "line1": plan.address_line1 or "",
            "city": plan.address_city or "",
            "state": plan.address_state or "",
            "postal_code": plan.address_postal_code or "",
            "country": plan.address_country or "IN",
        }
        result = await client.update_shipping_address(
            customer_email, plan.order_id, address, idem_key,
        )
        result.tool_name = "update_shipping_address"
        action_id = await _persist(action_repo, state, "update_shipping_address",
                                   {"order_id": plan.order_id, **address}, result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    elif plan.tool == "create_ticket":
        idem_key = f"{state.conversation_id}:{state.message_id}:ticket"
        result = await client.create_ticket(
            customer_email=customer_email,
            subject=plan.ticket_subject or "Support request",
            category=plan.ticket_category or "other",
            priority=plan.ticket_priority or "normal",
            body=plan.ticket_body or state.redacted_content,
            linked_order_id=plan.order_id,
            idempotency_key=idem_key,
        )
        result.tool_name = "create_ticket"
        action_id = await _persist(action_repo, state, "create_ticket",
                                   {"subject": plan.ticket_subject}, result)
        state.tool_results.append(result)
        state.action_ids.append(action_id)

    return state

async def _persist(repo, state: AgentState, tool_name: str, tool_input: dict, result) -> uuid.UUID:
    from app.config import settings  # noqa: PLC0415
    from app.db.session import is_real_session_down, mark_db_down  # noqa: PLC0415

    if is_real_session_down(repo._session):
        return result.action_id

    try:
        action = await repo.create(
            customer_id=state.customer_id,
            conversation_id=state.conversation_id,
            message_id=state.message_id,
            tool_name=tool_name,
            tool_input=tool_input,
            tool_result=result.data if result.ok else {"error": result.error},
            fingerprint=result.fingerprint,
            status="success" if result.ok else "error",
        )
        return action["id"]
    except Exception:
        mark_db_down(repo._session)
        if not settings.DEMO_MODE:
            raise
        return result.action_id

