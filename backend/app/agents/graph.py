"""
Agent graph - SPEC.md section 3.2.
Implements the full request lifecycle as a simple async pipeline.
Designed to be a drop-in replacement for LangGraph when that is installed,
but works without it via a plain async runner for local tests.

Node order:
  input_guard → memory → intent → supervisor_pass1 → knowledge → action →
  composer → supervisor_pass2 → output_guard → done
"""
from __future__ import annotations

import uuid
from typing import Callable, Awaitable

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentState
from app.agents.intent import run_intent_agent
from app.agents.knowledge import run_knowledge_agent
from app.agents.action import run_action_agent
from app.agents.supervisor import run_supervisor_pass1, run_supervisor_pass2
from app.agents.composer import run_composer
from app.guards.input_guard import run_input_guard
from app.guards.output_guard import run_output_guard
from app.core.embeddings import EmbeddingClient
from app.core.llm import LLMClient
from app.integrations.business_client import BusinessClient


async def run_graph(
    *,
    state: AgentState,
    llm: LLMClient,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    embedding_client: EmbeddingClient,
    business_client: BusinessClient,
    customer_email: str,
) -> AgentState:
    """
    Execute the full agent pipeline sequentially.
    Returns the final AgentState with final_reply populated.
    """
    # Step 1: Input guard
    state = run_input_guard(state)
    if state.injection_blocked:
        return run_output_guard(state)

    # Step 2: Memory engine (entity extraction, issue matching, thread loading)
    try:
        from app.memory.service import run_memory_service
        state = await run_memory_service(state, session, embedding_client)
    except Exception:
        # Memory is non-fatal — continue without it
        import logging as _log
        _log.getLogger("graph").warning("memory_service_failed; continuing without memory")

    # Step 3: Intent
    state = await run_intent_agent(state, llm)

    # Step 4: Supervisor pass 1
    state = await run_supervisor_pass1(state, llm)

    # Check repeat escalation threshold
    from app.config import settings
    if (
        state.contact_count >= settings.REPEAT_ESCALATE_AT
        and state.progress_score == 0.0
        and state.plan != "escalate"
    ):
        state.plan = "escalate"
        state.escalate_reason = (
            f"Customer contacted {state.contact_count} times without progress"
        )

    # Shortcut: escalate immediately (sensitive, explicit request, etc.)
    if state.plan == "escalate":
        state = await run_composer(state, llm)
        result = run_output_guard(state)
        await _maybe_enqueue_escalation(result, session, tenant_id, customer_email)
        return result

    # Step 5: Knowledge retrieval
    state = await run_knowledge_agent(state, session, tenant_id, embedding_client)

    # Step 6: Action (tool calls via business client)
    if state.plan in ("tool", "answer"):
        state = await run_action_agent(state, llm, session, business_client, customer_email)

    # Step 7: Compose reply
    state = await run_composer(state, llm)

    # Step 8: Supervisor pass 2 (verify completeness)
    state = await run_supervisor_pass2(state, llm)

    # If supervisor now wants escalation, rewrite reply
    if state.plan == "escalate":
        from app.guards.templates import ESCALATION_TEMPLATE
        state.draft_reply = ESCALATION_TEMPLATE.format(
            reason=state.escalate_reason or "your issue"
        )

    # Step 9: Output guard
    result = run_output_guard(state)

    # Step 10: Post-reply memory update (progress scoring)
    try:
        from app.memory.service import post_reply_memory_update
        await post_reply_memory_update(result, session)
    except Exception:
        pass

    # Enqueue escalation if needed
    if result.plan == "escalate":
        await _maybe_enqueue_escalation(result, session, tenant_id, customer_email)

    return result


async def _maybe_enqueue_escalation(
    state: AgentState,
    session: AsyncSession,
    tenant_id: uuid.UUID,
    customer_email: str,
) -> None:
    """Build handoff package and enqueue escalation."""
    try:
        from app.handoff.package import build_handoff_package
        from app.handoff.queue import enqueue_escalation
        pkg = build_handoff_package(state, customer_email=customer_email)
        await enqueue_escalation(state, pkg, session=session, tenant_id=tenant_id)
    except Exception:
        import logging as _log
        _log.getLogger("graph").warning("escalation_enqueue_failed")

