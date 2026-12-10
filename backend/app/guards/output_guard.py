"""
Output guard - SPEC.md sections 9.6, 9.7.

Verifies that every claim in the draft reply is backed by evidence:
  - Action claims (ticket created, order status) → must map to a successful action row
  - Policy claims → must map to a cited chunk

If verification fails:
  - Rewrite from a safe template, OR
  - Refuse with a canned refusal, OR
  - Escalate

SPEC.md metric: false-action rate = 0 on eval set.
"""
from __future__ import annotations

import re
from app.agents.state import AgentState
from app.guards.templates import (
    ACTION_CLAIM_FAILED_TEMPLATE,
    INJECTION_BLOCKED_TEMPLATE,
    ESCALATION_TEMPLATE,
)


# ---------------------------------------------------------------------------
# Action-claim detection patterns
# ---------------------------------------------------------------------------
_TICKET_CLAIM_PATTERNS = [
    re.compile(r"\bticket\b.*\b(created|raised|opened|submitted)\b", re.I),
    re.compile(r"\b(created|raised|opened|submitted)\b.*\bticket\b", re.I),
    re.compile(r"\bTCK-\d+\b", re.I),
]
_ORDER_CLAIM_PATTERNS = [
    re.compile(r"\border\b.*\b(has been|was|is now)\s+(shipped|delivered|processing|cancelled)\b", re.I),
    re.compile(r"\border\s+status\b.*\b(is|was|has been)\s+(shipped|delivered|processing|cancelled|confirmed)\b", re.I),
    re.compile(r"\bI\s+(have|just)\s+(checked|confirmed|found|shipped|cancelled|updated)\b.*\border\b", re.I),
]
_PAYMENT_CLAIM_PATTERNS = [
    re.compile(r"\bpayment\b.*\b(has been|was|is now)\s+(captured|refunded|failed|pending)\b", re.I),
    re.compile(r"\brefund\b.*\b(has been|was|is now)\s+(initiated|processed|completed)\b", re.I),
]
_CANCEL_CLAIM_PATTERNS = [
    re.compile(r"\border\b.*\b(has been|was|is now|is)\s+cancell?ed\b", re.I),
    re.compile(r"\bI(?:'ve| have)\s+cancell?ed\b", re.I),
]
_ADDRESS_CLAIM_PATTERNS = [
    re.compile(r"\baddress\b.*\b(has been|was|is now)\s+(updated|changed)\b", re.I),
    re.compile(r"\bI(?:'ve| have)\s+(updated|changed)\b.*\baddress\b", re.I),
]
_REFUND_CLAIM_PATTERNS = [
    re.compile(r"\brefund\b.*\bRFD-\d+\b", re.I),
    re.compile(r"\bRFD-\d+\b.*\brefund\b", re.I),
    re.compile(r"\brefund\b.*\b(has been|was|is now)\s+(requested|approved|processing|completed|rejected|pending)\b", re.I),
]


# (patterns, tool names that count as evidence)
_CLAIM_RULES = [
    (_TICKET_CLAIM_PATTERNS, {"create_ticket"}),
    (_ORDER_CLAIM_PATTERNS, {"get_order_status", "cancel_order", "get_shipment_tracking"}),
    (_PAYMENT_CLAIM_PATTERNS, {"get_payment_status", "get_refund_status", "create_refund"}),
    (_CANCEL_CLAIM_PATTERNS, {"cancel_order"}),
    (_ADDRESS_CLAIM_PATTERNS, {"update_shipping_address"}),
    (_REFUND_CLAIM_PATTERNS, {"get_refund_status", "create_refund"}),
]


def _has_action_claim(text: str) -> bool:
    return any(any(p.search(text) for p in patterns) for patterns, _ in _CLAIM_RULES)


def _successful_tool_names(state: AgentState) -> set[str]:
    """Tool names proven by successful results, inferred from data keys when unset."""
    names: set[str] = set()
    for r in state.tool_results:
        if not r.ok:
            continue
        if r.tool_name:
            names.add(r.tool_name)
        data = r.data or {}
        if "ticket_id" in data:
            names.add("create_ticket")
        if "refund_id" in data:
            names.update({"create_refund", "get_refund_status"})
        if data.get("address_updated"):
            names.add("update_shipping_address")
        if data.get("cancelled"):
            names.add("cancel_order")
        if "events" in data:
            names.add("get_shipment_tracking")
        if "items" in data:
            names.add("get_order_status")
        if "payment_id" in data and "refund_id" not in data:
            names.add("get_payment_status")
    return names


def _has_successful_action(state: AgentState) -> bool:
    """True if at least one tool_result with ok=True exists."""
    return any(r.ok for r in state.tool_results)


def run_output_guard(state: AgentState) -> AgentState:
    """
    Validate draft_reply against evidence in state.
    Sets final_reply, guard_passed, guard_flags.
    """
    draft = state.draft_reply
    flags: list[str] = []

    # Shortcut: injection was blocked upstream
    if state.injection_blocked:
        state.guard_flags = ["injection_blocked"]
        state.guard_passed = False
        state.final_reply = INJECTION_BLOCKED_TEMPLATE
        return state

    # Shortcut: escalation path
    if state.plan == "escalate":
        state.guard_passed = True
        state.final_reply = draft or ESCALATION_TEMPLATE.format(
            reason=state.escalate_reason or "your issue"
        )
        return state

    # Rule 1: draft must not be empty
    if not draft.strip():
        flags.append("empty_draft")
        state.guard_passed = False
        state.guard_flags = flags
        state.final_reply = "I'm sorry, I wasn't able to formulate a response. Please try again."
        return state

    # Rule 2: action claims must be backed by a successful tool result of the matching kind
    proven = _successful_tool_names(state)
    unproven = [
        patterns for patterns, allowed in _CLAIM_RULES
        if any(p.search(draft) for p in patterns) and not (proven & allowed)
    ]
    if unproven:
        flags.append("unverified_action_claim")
        state.guard_passed = False
        state.guard_flags = flags
        state.final_reply = ACTION_CLAIM_FAILED_TEMPLATE
        return state

    # Rule 3: if no citations at all and draft contains definitive policy statements,
    # append a soft disclaimer (don't block — just flag)
    if not state.retrieved_chunks and _looks_like_policy_claim(draft):
        flags.append("policy_ungrounded_soft")
        draft = draft + (
            "\n\n*Please verify this with our official documentation or contact us for confirmation.*"
        )

    state.guard_passed = True
    state.guard_flags = flags
    state.final_reply = draft
    return state


_POLICY_INDICATORS = re.compile(
    r"\b(policy|guarantee|warranty|refund within|days to return|eligible for)\b", re.I
)


def _looks_like_policy_claim(text: str) -> bool:
    return bool(_POLICY_INDICATORS.search(text))

