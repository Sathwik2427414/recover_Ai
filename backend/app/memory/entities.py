"""
Entity extractor - SPEC.md section 3.2 step 3.
Extracts order, payment, and ticket IDs from customer text using regex.
Returns structured entities dict suitable for JSONB storage and matching.
"""
from __future__ import annotations

import re
from typing import NamedTuple


class ExtractedEntities(NamedTuple):
    order_ids: list[str]
    payment_ids: list[str]
    ticket_ids: list[str]

    def to_dict(self) -> dict:
        return {
            "order_ids": self.order_ids,
            "payment_ids": self.payment_ids,
            "ticket_ids": self.ticket_ids,
        }

    def is_empty(self) -> bool:
        return not (self.order_ids or self.payment_ids or self.ticket_ids)


# Regex patterns - case-insensitive
_ORDER_RE = re.compile(
    r"\b(?:order|ord)[#\s\-]?([A-Z0-9]{4,20})\b",
    re.IGNORECASE,
)
_PAYMENT_RE = re.compile(
    r"\b(?:payment|pay|txn|transaction|ref)[#\s\-]?([A-Z0-9]{4,20})\b",
    re.IGNORECASE,
)
_TICKET_RE = re.compile(
    r"\b(?:ticket|case|issue|support)[#\s\-]?([A-Z0-9]{4,20})\b",
    re.IGNORECASE,
)
# Also match bare alphanumeric IDs that look like system IDs (e.g. ORD-12345)
_BARE_ORDER_RE = re.compile(r"\bORD[-]?(\d{3,12})\b")
_BARE_TICKET_RE = re.compile(r"\bTKT[-]?(\d{3,12})\b")
_BARE_PAYMENT_RE = re.compile(r"\bPAY[-]?(\d{3,12})\b")


def extract_entities(text: str) -> ExtractedEntities:
    """
    Extract order, payment, and ticket IDs from customer text.
    Returns deduplicated lists in upper case.
    """
    text_up = text.upper()

    order_ids: set[str] = set()
    payment_ids: set[str] = set()
    ticket_ids: set[str] = set()

    for m in _ORDER_RE.finditer(text):
        order_ids.add(m.group(1).upper())
    for m in _BARE_ORDER_RE.finditer(text_up):
        order_ids.add("ORD-" + m.group(1))

    for m in _PAYMENT_RE.finditer(text):
        payment_ids.add(m.group(1).upper())
    for m in _BARE_PAYMENT_RE.finditer(text_up):
        payment_ids.add("PAY-" + m.group(1))

    for m in _TICKET_RE.finditer(text):
        ticket_ids.add(m.group(1).upper())
    for m in _BARE_TICKET_RE.finditer(text_up):
        ticket_ids.add("TKT-" + m.group(1))

    return ExtractedEntities(
        order_ids=sorted(order_ids),
        payment_ids=sorted(payment_ids),
        ticket_ids=sorted(ticket_ids),
    )


def entities_overlap(a: dict, b: dict) -> bool:
    """Return True if any entity ID appears in both dicts."""
    for key in ("order_ids", "payment_ids", "ticket_ids"):
        set_a = set(a.get(key, []))
        set_b = set(b.get(key, []))
        if set_a & set_b:
            return True
    return False

