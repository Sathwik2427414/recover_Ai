"""
Supervisor agent - SPEC.md section 3.2 steps 5, 8.
Two passes:
  Pass 1: choose a plan (answer / clarify / escalate / tool)
  Pass 2: check completeness, update issue progress, decide final ANSWER/CLARIFY/ESCALATE
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.agents.state import AgentState
from app.config import settings
from app.core.llm import LLMClient


SYSTEM_PASS1 = """You are a support supervisor AI for an e-commerce company.
Given the customer context, decide the best plan.
Return JSON with:
- plan: answer / clarify / escalate / tool
- escalate_reason: why to escalate (or null)
- clarifying_question: what to ask (or null)

Escalate if:
  - Customer has contacted more than {repeat} times on the same issue without progress
  - Sentiment is frustrated AND contact_count >= 2
  - Sensitive flag is true
  - Customer explicitly requests a human

Choose "tool" if the customer needs order/payment/refund status, shipment tracking,
a cancellation, an address change, a refund, or a ticket created.
Choose "clarify" if critical information is missing (order ID, refund ID, new address, etc.).
Choose "answer" for knowledge-base questions.
Never say "I will" unless you have already done the action this turn."""

SYSTEM_PASS2 = """You are a support supervisor reviewing a draft reply.
Decide if the reply is complete and accurate.
Return JSON with:
- plan: answer / clarify / escalate
- escalate_reason: reason (or null)
- clarifying_question: follow-up question (or null)

If the reply adequately addresses the customer's need, return plan=answer.
If more clarification is needed, return plan=clarify.
If the issue is unresolved after tool calls failed, consider escalate."""


class SupervisorOutput(BaseModel):
    plan: Literal["answer", "clarify", "escalate", "tool"] = "answer"
    escalate_reason: str | None = None
    clarifying_question: str | None = None


async def run_supervisor_pass1(state: AgentState, llm: LLMClient) -> AgentState:
    system = SYSTEM_PASS1.format(repeat=settings.REPEAT_ESCALATE_AT)
    user = (
        f"Intents: {state.intents}\n"
        f"Urgency: {state.urgency}\n"
        f"Sentiment: {state.sentiment}\n"
        f"Sensitive: {state.sensitive}\n"
        f"Contact count on this issue: {state.contact_count}\n"
        f"Progress score: {state.progress_score}\n"
        f"Message: {state.redacted_content!r}"
    )
    result = await llm.complete(system=system, user=user, schema=SupervisorOutput)
    state.plan = result.plan
    state.escalate_reason = result.escalate_reason
    state.clarifying_question = result.clarifying_question
    return state


async def run_supervisor_pass2(state: AgentState, llm: LLMClient) -> AgentState:
    tool_summary = "none"
    if state.tool_results:
        ok_count = sum(1 for r in state.tool_results if r.ok)
        err_count = len(state.tool_results) - ok_count
        tool_summary = f"{ok_count} successful, {err_count} failed"

    user = (
        f"Original intents: {state.intents}\n"
        f"Tool calls: {tool_summary}\n"
        f"Knowledge confidence: {state.knowledge_confidence:.2f}\n"
        f"Draft reply: {state.draft_reply!r}"
    )
    result = await llm.complete(system=SYSTEM_PASS2, user=user, schema=SupervisorOutput)
    state.plan = result.plan
    if result.escalate_reason:
        state.escalate_reason = result.escalate_reason
    if result.clarifying_question:
        state.clarifying_question = result.clarifying_question
    return state

