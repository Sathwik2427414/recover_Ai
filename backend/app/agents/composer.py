"""
Response composer - SPEC.md section 3.2 step 9.
Writes the reply from a structured fact sheet containing ONLY:
  - Cited KB passages
  - Successful tool results
  - Clarifying question (if plan=clarify)
  - Escalation message (if plan=escalate)

Never invents facts. Reply is grounded in state only.
"""
from __future__ import annotations

import json
from pydantic import BaseModel
from app.agents.state import AgentState
from app.core.llm import LLMClient
from app.guards.templates import ESCALATION_TEMPLATE, CLARIFY_TEMPLATE


SYSTEM_PROMPT = """You are a customer support reply writer for an e-commerce company.
Write a helpful, empathetic reply using ONLY the facts provided in the fact sheet.
Do NOT invent order IDs, ticket numbers, amounts, or policies not in the fact sheet.
Be concise and professional. Format: plain prose, no markdown headers."""


class ComposerOutput(BaseModel):
    reply: str


def _build_fact_sheet(state: AgentState) -> str:
    parts: list[str] = []

    if state.tool_results:
        for r in state.tool_results:
            if r.ok and r.data:
                parts.append(f"Tool result: {json.dumps(r.data, default=str)}")
            elif not r.ok:
                parts.append(f"Tool failed: {r.error}")

    if state.retrieved_chunks:
        parts.append("Knowledge base passages:")
        for c in state.retrieved_chunks[:3]:
            parts.append(f'  [{c.document_title}]: "{c.passage}"')

    return "\n".join(parts) if parts else "No supporting data available."


async def run_composer(state: AgentState, llm: LLMClient) -> AgentState:
    """
    Build the draft reply.
    For escalate/clarify, use safe templates without calling the LLM.
    For answer/tool, call the LLM with the fact sheet.
    """
    if state.plan == "escalate":
        state.draft_reply = ESCALATION_TEMPLATE.format(
            reason=state.escalate_reason or "your issue"
        )
        return state

    if state.plan == "clarify":
        state.draft_reply = CLARIFY_TEMPLATE.format(
            question=state.clarifying_question or "more details about your request"
        )
        return state

    fact_sheet = _build_fact_sheet(state)
    user_msg = (
        f"Customer message: {state.redacted_content!r}\n\n"
        f"Fact sheet:\n{fact_sheet}"
    )
    result = await llm.complete(
        system=SYSTEM_PROMPT,
        user=user_msg,
        schema=ComposerOutput,
    )
    state.draft_reply = result.reply
    return state

