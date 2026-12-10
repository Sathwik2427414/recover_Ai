"""
Tool JSON schemas for LLM function-calling - SPEC.md section 9.5.
Every tool is a Python function with a Pydantic argument model.
These are registered here so any LLM provider can call them.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class GetOrderStatusArgs(BaseModel):
    order_id: str = Field(
        ...,
        description="Order ID in format ORD-XXXXXX (6 digits)",
        pattern=r"^ORD-\d{6}$",
    )


class GetPaymentStatusArgs(BaseModel):
    payment_id: Optional[str] = Field(
        None,
        description="Payment ID in format PAY-XXXX (4+ digits)",
        pattern=r"^PAY-\d{4,}$",
    )
    order_id: Optional[str] = Field(
        None,
        description="Order ID to look up payment by order",
        pattern=r"^ORD-\d{6}$",
    )


class CreateTicketArgs(BaseModel):
    subject: str = Field(..., description="Short summary of the issue", max_length=200)
    category: str = Field(..., description="Issue category: payment, delivery, refund, product, other")
    priority: str = Field(..., description="Priority: low, normal, high, urgent")
    body: str = Field(..., description="Detailed description of the issue")
    linked_order_id: Optional[str] = Field(
        None,
        description="Related order ID if applicable",
        pattern=r"^ORD-\d{6}$",
    )


class GetRefundStatusArgs(BaseModel):
    refund_id: Optional[str] = Field(
        None,
        description="Refund ID in format RFD-XXXX (4+ digits)",
        pattern=r"^RFD-\d{4,}$",
    )
    order_id: Optional[str] = Field(
        None,
        description="Order ID to look up the refund for",
        pattern=r"^ORD-\d{6}$",
    )


class GetShipmentTrackingArgs(BaseModel):
    order_id: str = Field(
        ...,
        description="Order ID in format ORD-XXXXXX (6 digits)",
        pattern=r"^ORD-\d{6}$",
    )


class CreateRefundArgs(BaseModel):
    order_id: str = Field(..., description="Order to refund", pattern=r"^ORD-\d{6}$")
    reason: str = Field(..., description="Reason for the refund", max_length=200)


class CancelOrderArgs(BaseModel):
    order_id: str = Field(..., description="Order to cancel", pattern=r"^ORD-\d{6}$")
    reason: Optional[str] = Field(None, description="Reason for cancellation", max_length=200)


class UpdateShippingAddressArgs(BaseModel):
    order_id: str = Field(..., description="Order whose address to update", pattern=r"^ORD-\d{6}$")
    line1: str = Field(..., description="Address line 1", max_length=200)
    city: str = Field(..., description="City", max_length=100)
    state: str = Field(..., description="State", max_length=100)
    postal_code: str = Field(..., description="Postal code", pattern=r"^\d{4,10}$")
    country: str = Field("IN", description="Country code", max_length=2)


# Tool schemas exported as JSON schemas for LLM providers
TOOL_SCHEMAS = [
    {
        "name": "get_order_status",
        "description": "Check the current status of a customer order. Only call with a valid ORD-XXXXXX id.",
        "parameters": GetOrderStatusArgs.model_json_schema(),
    },
    {
        "name": "get_payment_status",
        "description": "Check the status of a payment. Provide payment_id OR order_id (not both).",
        "parameters": GetPaymentStatusArgs.model_json_schema(),
    },
    {
        "name": "create_ticket",
        "description": "Create a support ticket for an issue that needs follow-up. Check for existing tickets first.",
        "parameters": CreateTicketArgs.model_json_schema(),
    },
    {
        "name": "get_refund_status",
        "description": "Check the status of a refund. Provide refund_id OR order_id (not both).",
        "parameters": GetRefundStatusArgs.model_json_schema(),
    },
    {
        "name": "get_shipment_tracking",
        "description": "Get the shipment tracking events for an order.",
        "parameters": GetShipmentTrackingArgs.model_json_schema(),
    },
    {
        "name": "create_refund",
        "description": "Request a refund for an order. Refunds above the auto-approval limit require human approval and will be escalated.",
        "parameters": CreateRefundArgs.model_json_schema(),
    },
    {
        "name": "cancel_order",
        "description": "Cancel an order. Only possible before it ships and within the cancellation window.",
        "parameters": CancelOrderArgs.model_json_schema(),
    },
    {
        "name": "update_shipping_address",
        "description": "Change the shipping address of an order before it ships.",
        "parameters": UpdateShippingAddressArgs.model_json_schema(),
    },
]

