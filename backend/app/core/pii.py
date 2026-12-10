"""
PII masking utilities - SPEC.md section 10.1.
Masks card numbers, national IDs, PANs, phone numbers, emails in content_redacted.
The original content is never modified.
"""
from __future__ import annotations
import re

_CARD_PATTERN = re.compile(r'\b(?:\d{4}[-\s]?){3}\d{4}\b')
_PHONE_PATTERN = re.compile(r'\b(?:\+91|0)?[6-9]\d{9}\b')
_EMAIL_PATTERN = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')
_PAN_PATTERN = re.compile(r'\b[A-Z]{5}[0-9]{4}[A-Z]\b')
_NATIONAL_ID_PATTERN = re.compile(r'\b\d{12}\b')

PII_MASK = "[REDACTED]"


def mask_pii(text: str) -> str:
    """Mask PII in text for the redacted copy. Original is never modified."""
    result = text
    result = _CARD_PATTERN.sub(PII_MASK, result)
    result = _NATIONAL_ID_PATTERN.sub(PII_MASK, result)
    result = _PAN_PATTERN.sub(PII_MASK, result)
    result = _PHONE_PATTERN.sub(PII_MASK, result)
    result = _EMAIL_PATTERN.sub(PII_MASK, result)
    return result
