"""
Safe response templates - SPEC.md section 9.7.
Used by the output guard when the draft cannot be verified.
Never hard-code policy claims here — only safe, non-committal wording.
"""
from __future__ import annotations

INJECTION_BLOCKED_TEMPLATE = (
    "I'm sorry, I can only help with questions about your orders, payments, "
    "and product support. Please rephrase your question."
)

ACTION_CLAIM_FAILED_TEMPLATE = (
    "I wasn't able to complete that action at this time. "
    "Please try again in a moment, or contact our support team for assistance."
)

ESCALATION_TEMPLATE = (
    "I'm connecting you with one of our support specialists who can help with {reason}. "
    "They will have your full conversation history. "
    "Please hold on — a team member will be with you shortly."
)

CLARIFY_TEMPLATE = (
    "To help you better, could you please provide: {question}"
)

NOT_FOUND_TEMPLATE = (
    "I wasn't able to find the information you're looking for in our knowledge base. "
    "For the most accurate and up-to-date information, "
    "please contact our support team directly."
)

RATE_LIMITED_TEMPLATE = (
    "You've sent quite a few messages recently. "
    "Please wait a moment before sending another message."
)

