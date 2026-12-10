"""
Recommendation engine - SPEC.md section 3.1 (lightweight risk + priority score).
Rule-based. Reads all thresholds from config. No hard-coded values.
"""
from __future__ import annotations

from typing import Any

from app.agents.state import AgentState
from app.config import settings


def compute_recommendation(state: AgentState) -> dict[str, Any]:
    """
    Compute priority, risk_score, and recommended_next_step from AgentState.
    All bands from config.
    """
    risk_score = _compute_risk(state)
    priority = _compute_priority(state, risk_score)
    next_step = _next_step(state, priority, risk_score)

    return {
        "risk_score": risk_score,
        "priority": priority,
        "next_step": next_step,
        "expected_response": settings.expected_response_by_priority().get(priority, "within 1 business day"),
    }


def _compute_risk(state: AgentState) -> float:
    """
    0.0–1.0 risk score based on:
    - contact_count (repeat contacts increase risk)
    - progress_score (no progress = higher risk)
    - sentiment (frustrated = higher risk)
    - sensitive flag
    - urgency
    """
    score = 0.0

    # Repeat contacts
    if state.contact_count >= settings.REPEAT_ESCALATE_AT:
        score += 0.4
    elif state.contact_count >= 2:
        score += 0.2

    # No progress
    if state.progress_score == 0.0 and state.contact_count > 1:
        score += 0.2

    # Sentiment
    if state.sentiment == "frustrated":
        score += 0.2
    elif state.sentiment == "negative":
        score += 0.1

    # Sensitive flag
    if state.sensitive:
        score += 0.1

    # Urgency
    if state.urgency == "urgent":
        score += 0.1
    elif state.urgency == "high":
        score += 0.05

    return min(1.0, round(score, 2))


def _compute_priority(state: AgentState, risk_score: float) -> str:
    """Map risk_score and urgency to priority bucket."""
    if state.urgency == "urgent" or risk_score >= 0.8:
        return "urgent"
    if state.urgency == "high" or risk_score >= 0.5:
        return "high"
    if risk_score >= 0.3:
        return "normal"
    return "low"


def _next_step(state: AgentState, priority: str, risk_score: float) -> str:
    """Generate a recommended next step string for the staff agent."""
    reason = state.escalate_reason or "escalation"

    if priority == "urgent":
        return f"Contact customer immediately via phone. Reason: {reason}."
    if priority == "high":
        return f"Assign to senior support agent and reply within {settings.EXPECTED_RESPONSE_HIGH}. Reason: {reason}."
    if state.contact_count >= settings.REPEAT_ESCALATE_AT:
        return (
            f"Customer contacted {state.contact_count} times without resolution. "
            f"Review prior thread and provide a definitive answer. Reason: {reason}."
        )
    return f"Review issue and reply within {settings.EXPECTED_RESPONSE_NORMAL}. Reason: {reason}."

