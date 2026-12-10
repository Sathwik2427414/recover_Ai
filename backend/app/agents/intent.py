"""
Intent agent - SPEC.md section 3.2 step 4.
Multi-label intent classification, urgency, sentiment, sensitivity flag.
All output is Pydantic-validated structured JSON — no free-text parsing.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.agents.state import AgentState
from app.core.llm import LLMClient


VALID_INTENTS = [
    "order_status", "payment_status", "return_request", "refund_inquiry",
    "tracking_inquiry", "cancel_request", "address_change",
    "product_question", "account_help", "complaint", "compliment",
    "escalation_request", "other",
]

SYSTEM_PROMPT = """You are an intent classifier for an e-commerce customer support system.
Analyse the customer message and return a JSON object with:
- intents: list of intent labels (from the allowed set)
- urgency: one of low / normal / high / urgent
- sentiment: one of positive / neutral / negative / frustrated
- sensitive: true if the message involves threats, legal action, media, or personal crisis

Allowed intents: order_status, payment_status, return_request, refund_inquiry,
tracking_inquiry, cancel_request, address_change, product_question, account_help,
complaint, compliment, escalation_request, other.

Be conservative — pick only the most relevant 1-3 intents.
Treat "where is my order" as order_status.
Treat "my payment failed" as payment_status.
Treat "cancel my order" as cancel_request.
Treat "change my address" as address_change.
Treat "where is my package / tracking" as tracking_inquiry.
Never hallucinate intents not in the allowed set."""


class IntentOutput(BaseModel):
    intents: list[str] = Field(default_factory=lambda: ["other"])
    urgency: Literal["low", "normal", "high", "urgent"] = "normal"
    sentiment: Literal["positive", "neutral", "negative", "frustrated"] = "neutral"
    sensitive: bool = False


async def run_intent_agent(state: AgentState, llm: LLMClient) -> AgentState:
    """
    Classify the customer message and populate state.intents, .urgency,
    .sentiment, .sensitive.
    Uses redacted_content to avoid sending PII to the LLM.
    """
    user_msg = f"Customer message: {state.redacted_content!r}"
    result = await llm.complete(
        system=SYSTEM_PROMPT,
        user=user_msg,
        schema=IntentOutput,
    )

    # Sanitise — only keep known intents
    state.intents = [i for i in result.intents if i in VALID_INTENTS] or ["other"]
    state.urgency = result.urgency
    state.sentiment = result.sentiment
    state.sensitive = result.sensitive
    return state

