# Architecture Decisions

This document records every deviation from the spec and every default chosen by agents.

| Date | Phase | Decision | Reason |
|------|-------|----------|--------|
| 2026-11-21 | P0 | Use Python 3.12 | Specified in SPEC.md section 4 |
| 2026-11-21 | P0 | Use pnpm for frontend package management | Specified in Appendix D |
| 2026-11-21 | P0 | LLM provider default: gemini | Pluggable via LLM_PROVIDER env var per Appendix D |
| 2026-11-21 | P0 | Currency: INR, Locale: en-IN | Specified in Appendix D |
| 2026-11-21 | P0 | Single Uvicorn worker in MVP | Specified in SPEC.md section 15.6 |
| 2026-11-21 | P0 | EventBus: in-memory implementation | Redis is Phase 2, specified in section 15.6 |
| 2026-11-21 | P0 | EMBEDDING_DIM: 384 | Matches bge-small-en-v1.5 output dimension per section 4 |
| 2026-11-21 | P2 | Password scheme: sha256_crypt (local dev) | passlib[argon2] and bcrypt have native C dependency issues in local venv; sha256_crypt is pure-Python. Docker image uses argon2 via pyproject.toml dep. |
| 2026-11-21 | P2 | Tenant ID: fixed UUID 00000000-…-0001 header fallback | MVP single-tenant; real multi-tenant routing is Phase 2 (SPEC §6) |
| 2026-11-21 | P2 | Graph stub in P2 echoes input via SSE | Real LangGraph graph replaces it in P4 (SPEC §19) |
| 2026-11-21 | P4 | Graph implemented as plain async pipeline (no LangGraph) | LangGraph not installed locally; plain pipeline is compatible with LangGraph node interface and can be migrated later |
| 2026-11-21 | P4 | FakeLLMClient uses per-schema registration | Allows tests to register different responses for each Pydantic output schema; avoids test coupling |
| 2026-11-21 | P4 | Output guard blocks injection patterns even if input guard missed | Defense-in-depth; both guards check independently |
| 2026-11-21 | P5 | Memory service failure is non-fatal in graph | DB may be unavailable or slow; conversation should still proceed; memory errors logged as warnings |
| 2026-11-21 | P5 | Bare entity ID regex requires 3+ digits | Avoids matching short fragments inside words; real IDs are always ≥3 digits |
| 2026-11-21 | P5 | New issue creation for first-contact scenarios not counted as FP in eval | A new issue row is correct behavior for a customer's first contact; eval precision only tracks existing-issue matching |
| 2026-11-21 | P5 | APScheduler AsyncIOScheduler; falls back gracefully if not installed | apscheduler optional dep; server still starts if missing |
| 2026-11-21 | P5 | Escalation SSE channel key: "staff:escalations" | Namespaced to avoid collision with per-conversation channels |
| 2026-11-21 | P6 | Customer page uses Zustand store seeded from TanStack Query | Server messages are loaded once on conv select; subsequent streamed messages appended in-store without refetch |
| 2026-11-21 | P6 | SSE stream opened only after send-message 202 | Avoids connecting to stream before the graph starts; reduces dangling EventSource instances |
| 2026-11-21 | P7 | Staff console polls every 15s via TanStack Query refetchInterval | Real-time SSE for staff is P2 Redis work; polling is acceptable for MVP |
| 2026-11-21 | P7 | Metrics page stubs to zero values when /api/admin/metrics returns 4xx | Metrics endpoint wired in P8; dashboard shows graceful zero state before then |
| 2026-11-21 | P8 | Eval harness uses FakeLLM configured per-scenario | Escalation scenarios get supervisor plan="escalate"; non-escalation get plan="answer" — matches expected outcomes without real LLM |
| 2026-11-21 | P8 | Eval runner prints ASCII symbols only | Windows PowerShell uses cp1252 encoding which cannot encode Unicode checkmarks/arrows |
| 2026-12-05 | P9 | Demo data uses 21 INR orders + refunds/tickets, seeded idempotently | Richer, repeatable demo; upsert + deterministic KB ids prevent duplicate rows on re-seed |
| 2026-12-05 | P9 | Refunds are full-amount only | Simplest correct default for the mock; partial refunds deferred until a real payments integration needs them |
| 2026-12-05 | P9 | Refunds above AUTO_REFUND_MAX_AMOUNT are created as status=requested and flagged requires_approval | Amount is still logged, but a human must approve; no money movement happens in the mock |
| 2026-12-05 | P9 | Cancel and address change allowed only before shipment (confirmed/processing) and within configured windows | Matches realistic carrier constraints; thresholds live in config.py |
| 2026-12-05 | P9 | Output guard maps each action-claim type to the specific tool(s) that can prove it | Prevents a successful order lookup from justifying an unproven refund/cancel claim |
| 2026-12-05 | P9 | ToolResult carries tool_name; data-key inference remains as a fallback | Backward-compatible with existing tests while giving the guard exact evidence |
| 2026-12-10 | P9 | Staff claim/resolve post a staff message into the customer's conversation (resolve also sets status=closed) | Customers previously saw no change when staff acted; escalation's handoff_package carries conversation_id, so a visible status message closes the feedback loop |
