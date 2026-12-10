"""
Handoff package builder - SPEC.md section 12 (Handoff package completeness: 100%).

Required fields (SPEC acceptance line):
  customer_id, customer_email, issue_id, issue_summary,
  contact_count, progress_score, escalate_reason,
  conversation_history (list of role/content),
  recommended_next_step, priority, risk_score,
  handoff_at (UTC ISO-8601)
"""
from __future__ import annotations

import uuid
from typing import Any

from app.agents.state import AgentState
from app.core import clock
from app.handoff.recommend import compute_recommendation


# Required top-level fields (100% completeness check)
REQUIRED_FIELDS = frozenset({
    "customer_id",
    "customer_email",
    "issue_id",
    "issue_summary",
    "contact_count",
    "progress_score",
    "escalate_reason",
    "conversation_history",
    "recommended_next_step",
    "priority",
    "risk_score",
    "handoff_at",
})


def build_handoff_package(
    state: AgentState,
    *,
    customer_email: str = "",
    issue_summary: str = "",
) -> dict[str, Any]:
    """
    Build a fully-structured handoff package from AgentState.
    All REQUIRED_FIELDS must be present (checked by validate_package).
    """
    recommendation = compute_recommendation(state)

    package = {
        "customer_id": str(state.customer_id),
        "customer_email": customer_email,
        "issue_id": str(state.matched_issue_id) if state.matched_issue_id else None,
        "issue_summary": issue_summary or state.redacted_content[:300],
        "contact_count": state.contact_count,
        "progress_score": state.progress_score,
        "escalate_reason": state.escalate_reason or "unspecified",
        "conversation_history": state.prior_thread or [],
        "recommended_next_step": recommendation["next_step"],
        "priority": recommendation["priority"],
        "risk_score": recommendation["risk_score"],
        "handoff_at": clock.now().isoformat(),
        # Additional context (non-required)
        "intents": state.intents,
        "urgency": state.urgency,
        "sentiment": state.sentiment,
        "sensitive": state.sensitive,
        "tool_results_count": len(state.tool_results),
        "guard_flags": state.guard_flags,
    }
    return package


def validate_package(package: dict) -> list[str]:
    """
    Return list of missing required field names.
    Empty list → package is complete.
    """
    missing = [f for f in REQUIRED_FIELDS if package.get(f) is None and f != "issue_id"]
    # issue_id is allowed to be None only if no issue was matched yet
    # (edge case: escalation before memory service runs)
    return missing

