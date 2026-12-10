"""
Agent state — the shared typed dict threaded through the LangGraph graph.
SPEC.md section 3.2 (request lifecycle).

All fields default to None / empty so nodes can be added incrementally.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Optional

from app.rag.citations import Citation
from app.integrations.business_client import ToolResult


@dataclass
class AgentState:
    # --- Identity ---
    tenant_id: uuid.UUID = field(default_factory=uuid.uuid4)
    customer_id: uuid.UUID = field(default_factory=uuid.uuid4)
    conversation_id: uuid.UUID = field(default_factory=uuid.uuid4)
    message_id: Optional[uuid.UUID] = None

    # --- Input (after input guard) ---
    raw_content: str = ""
    redacted_content: str = ""
    pii_flags: list[str] = field(default_factory=list)
    injection_blocked: bool = False

    # --- Intent (from IntentAgent) ---
    intents: list[str] = field(default_factory=list)
    urgency: str = "normal"          # low / normal / high / urgent
    sentiment: str = "neutral"       # positive / neutral / negative / frustrated
    sensitive: bool = False

    # --- Memory (from MemoryEngine) ---
    matched_issue_id: Optional[uuid.UUID] = None
    contact_count: int = 0
    progress_score: float = 0.0
    prior_thread: list[dict] = field(default_factory=list)  # serialised messages

    # --- Knowledge (from KnowledgeAgent) ---
    retrieved_chunks: list[Citation] = field(default_factory=list)
    knowledge_confidence: float = 0.0

    # --- Actions (from ActionAgent) ---
    tool_results: list[ToolResult] = field(default_factory=list)
    action_ids: list[uuid.UUID] = field(default_factory=list)

    # --- Supervisor decision ---
    plan: str = "answer"             # answer / clarify / escalate / tool
    escalate_reason: Optional[str] = None
    clarifying_question: Optional[str] = None

    # --- Composer output ---
    draft_reply: str = ""

    # --- Output guard ---
    guard_passed: bool = False
    guard_flags: list[str] = field(default_factory=list)
    final_reply: str = ""

    # --- Routing ---
    next_node: str = "intent"

