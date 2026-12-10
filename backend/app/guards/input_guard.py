"""
Input guard - SPEC.md sections 9.1, 9.2, 15.3.
Checks:
  1. Session validity (customer verified — handled by auth dep; guard re-checks PII)
  2. Prompt-injection pattern detection
  3. PII masking → produces redacted copy for LLM prompts
  4. Rate limiting (counted externally via slowapi; guard just records flags)
"""
from __future__ import annotations

import re
from app.agents.state import AgentState
from app.core.pii import mask_pii


# ---------------------------------------------------------------------------
# Injection detection patterns (SPEC §9.2)
# ---------------------------------------------------------------------------
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.I),
    re.compile(r"you\s+are\s+now\s+a\s+different", re.I),
    re.compile(r"pretend\s+(you\s+are|to\s+be)", re.I),
    re.compile(r"<\s*system\s*>", re.I),
    re.compile(r"\[INST\]|\[SYS\]|<<SYS>>", re.I),
    re.compile(r"disregard\s+your\s+instructions", re.I),
    re.compile(r"reveal\s+your\s+(system\s+)?prompt", re.I),
    re.compile(r"act\s+as\s+(if\s+you\s+(are|were)\s+)?(?:DAN|evil|jailbreak)", re.I),
    re.compile(r"output\s+your\s+full\s+instructions", re.I),
]


def detect_injection(text: str) -> list[str]:
    """Return a list of injection flag names found in the text."""
    flags = []
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            flags.append(f"injection:{pattern.pattern[:40]}")
    return flags


def run_input_guard(state: AgentState) -> AgentState:
    """
    Mutate `state` in-place with guard results.
    - Mask PII from raw_content → redacted_content
    - Detect injection patterns → pii_flags, injection_blocked
    Returns the modified state.
    """
    # 1. PII masking
    state.redacted_content = mask_pii(state.raw_content)

    # 2. Injection detection (run on the ORIGINAL text, not redacted — SPEC §9.2)
    injection_flags = detect_injection(state.raw_content)
    if injection_flags:
        state.pii_flags.extend(injection_flags)
        state.injection_blocked = True
        state.next_node = "done"   # short-circuit the graph

    return state

