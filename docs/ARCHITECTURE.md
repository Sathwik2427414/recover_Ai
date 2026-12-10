# ResolveAI — End-to-End Architecture (Code-Accurate)

This document maps the current codebase as implemented (not the missing `docs/SPEC.md`). It is intended to let a new engineer understand, install, run, and verify the system.

## 1. What this project is
ResolveAI is a full-stack AI customer-support system for e-commerce.
- Customer portal (`/customer`): login, create/list conversations, chat, see cited sources and escalation notice, receive live assistant/staff replies over SSE.
- Staff console (`/staff`): view/claim/reply/resolve escalations with a handoff package.
- Admin (`/admin/metrics`, `/admin/eval`, `/admin/kb`): metrics dashboard, eval report view, KB upload/list.
- Backend (`FastAPI`): auth, chat, agent pipeline, guards, memory, RAG, mock business tools, handoff, jobs, eval harness.

Primary references in repo: `README.md`, `AGENTS.md`, `docs/DECISIONS.md`, `Makefile`, `docker-compose.yml`, `.env.example`, `backend/openapi.json`, `seed/*`.

## 2. Runtime topology

```text
Browser (Next.js App Router)
  ├─ /login, /customer, /staff, /admin/*
  ├─ fetch /api/*  (same origin)
  └─ EventSource /api/conversations/{id}/stream
        │
        ▼
Next.js rewrite (frontend/next.config.ts)
  /api/:path*  ->  BACKEND_URL/:path*   (prefix stripped)
        │
        ▼
FastAPI app (backend/app/main.py)
  ├─ routers: health/auth/chat/staff/issues/kb/admin/mock
  ├─ middleware: CORS, trace-id, CSRF (X-Requested-With on mutating requests)
  ├─ in-memory SSE EventBus (process-local)
  ├─ APScheduler jobs (SLA sweep + retention)
  └─ Agent graph (async pipeline) + guards + memory + RAG + business tool client
        │
        ├─ PostgreSQL 16 + pgvector (main DB + mock_biz schema)
        └─ Mock business API mounted in same FastAPI app (/mock/v1)
```

## 3. Repo map (every file) and responsibility

### Root
| Path | What it does |
|---|---|
| `README.md` | Product/arch overview, quickstart, demo creds, benchmarks, config table. |
| `AGENTS.md` | Agent implementation rules (read spec, no hard-coded thresholds, use `clock.now()`, guarded replies, no PII/secrets, tests required). |
| `Makefile` | Canonical commands (`up/down/migrate/seed/demo/test/lint/eval/api-types/health`). Uses `uv` + `pnpm` + `docker compose`. |
| `docker-compose.yml` | Full stack: `db` (pgvector/pg16), `backend` (uvicorn --reload), `frontend` (pnpm dev), volumes/mounts. |
| `.env.example` | Env template (DB/JWT/LLM/embeddings/CORS/demo/thresholds). Copy to `.env`. |
| `.env` | Local env used by docker-compose/backend (created from example; not committed). |
| `.gitignore` | Ignores venv/node_modules/.next/.env/logs/uploads/caches. |
| `docs/DECISIONS.md` | Deviation/default log (P0-P8 decisions; notes SPEC.md missing in practice). |
| `docs/ARCHITECTURE.md` | This document. |

### Seed data (`seed/`)
| Path | What it does |
|---|---|
| `seed/customers.json` | Demo customers (UUID/email/name/verification_code/scenarios). |
| `seed/orders.json` | Demo orders for mock business schema. |
| `seed/scenarios.yaml` | 10 eval scenarios (S01-S10) with expected escalation outcomes. |

### Agent rules/workflows (`.agents/`)
| Path | What it does |
|---|---|
| `.agents/rules/backend.md` | Backend layering/typing/tenant-safety/clock/config rules. |
| `.agents/rules/frontend.md` | App Router/TanStack/Zustand/tokens/a11y/generated-types rules. |
| `.agents/rules/guards.md` | Guard/composer safety invariants (G1-G8, no bypass). |
| `.agents/rules/migrations.md` | Alembic-only/reversible migration rules. |
| `.agents/rules/testing.md` | Test policy (FakeLLM, no network unit tests, isolation, run make test). |
| `.agents/workflows/contract-check.md` | API contract regen/type-check workflow. |
| `.agents/workflows/verify-phase.md` | Phase verification workflow (tests, readyz, UI screenshots). |

### CI (`.github/workflows/ci.yml`)
- Jobs: `backend` (Postgres service, uv install, ruff, mypy, alembic up/down, pytest), `frontend` (pnpm install, type-check, lint, vitest), `api-contract` (checks generated `frontend/src/types/api.d.ts` exists).

## 4. Backend (FastAPI) — file map and behavior

### Entry/config/ops
| Path | Key responsibility |
|---|---|
| `backend/pyproject.toml` | Python>=3.12 deps (FastAPI, SQLAlchemy async, asyncpg, Alembic, pgvector, passlib, jose, httpx, sentence-transformers, pypdf/docx/markdown, APScheduler, structlog, langgraph/langchain-core declared, slowapi, aiofiles). Pytest/ruff/mypy config. |
| `backend/uv.lock` | Locked Python dependency graph. |
| `backend/Dockerfile` | Python 3.12-slim, installs `uv`, `uv pip install --system -e .`, copies app/migrations/eval, runs uvicorn. |
| `backend/alembic.ini` | Alembic config (`script_location = migrations`, default URL overridden by env in `migrations/env.py`). |
| `backend/openapi.json` | Exported OpenAPI contract used by frontend type generation. |
| `backend/app/__init__.py` | Package marker. |
| `backend/app/main.py` | FastAPI app + lifespan (`probe_db_startup` in demo, start scheduler), CORS, trace-id middleware, CSRF middleware (`X-Requested-With: resolveai` for mutating non-exempt paths), exception handlers, router registration. |
| `backend/app/config.py` | Central `Settings` (pydantic-settings, `.env`): DB/JWT/LLM/embeddings/business/CORS/demo/thresholds/SLA/retention/rate limit/risk/response-time helpers. |
| `backend/app/deps.py` | DI: DB session (`get_session`), tenant resolver (`X-Tenant-Id` UUID or fixed demo tenant), customer/staff auth dependencies (cookie JWT decode + DB lookup; demo fallback user). |
| `backend/app/errors.py` | `ResolveAIError` hierarchy + JSON error response handlers. |
| `backend/app/logging.py` | structlog JSON logging config (`configure_logging/get_logger`). |

### API layer (`backend/app/api/`)
| Path | Endpoints / role |
|---|---|
| `api/health.py` | `GET /healthz` (liveness), `GET /readyz` (DB select 1). |
| `api/auth.py` | Customer OTP verify/login/logout (`/auth/customer/*`), staff login/logout (`/auth/staff/*`), `GET /auth/me`. Sets HttpOnly JWT cookies (`resolveai_customer`/`resolveai_staff`), CSRF depends. |
| `api/chat.py` | Conversation CRUD/list, `POST /{id}/messages` (202), `GET /{id}/messages`, `GET /{id}/stream` (SSE). Stores customer message, schedules graph via `asyncio.create_task`, publishes token/message/done events to EventBus. Demo in-memory fallback when DB unavailable. |
| `api/staff.py` | Staff escalation queue/detail/claim/resolve, staff reply endpoint; RBAC (`require_staff/require_supervisor_or_admin`); publishes staff reply + escalation SSE events. Demo fallbacks. |
| `api/issues.py` | `GET /issues?status=` for current customer (tenant+customer filtered). |
| `api/kb.py` | KB document list/upload/download/delete/reindex. Upload stores file then schedules `ingest_document` background task. Tenant/staff scoped. |
| `api/admin.py` | `GET /admin/metrics` and alias `/admin/metrics/summary`, `GET /admin/eval/summary`. Computes live metrics from DB and merges eval report from `eval_reports/`. |

### Core (`backend/app/core/`)
| Path | Key responsibility |
|---|---|
| `core/clock.py` | `now()/today()/utcnow_naive()`; demo offset support (`set_demo_offset/reset_demo_clock`) — all time should flow through here. |
| `core/security.py` | Password hash/verify (`passlib`), JWT create/decode (`python-jose`), auth cookie constants. |
| `core/sse.py` | In-process `EventBus` (per-conversation subscriber queues, pending-event buffer, heartbeat pings, ring-buffer cap) + `format_sse()`. |
| `core/pii.py` | PII masking (email/phone/card/order-like IDs) used for `content_redacted` and safe logs. |
| `core/embeddings.py` | Embedding client abstraction (`FakeEmbeddingClient` deterministic hash vectors; real model wrapper via sentence-transformers when configured). |
| `core/llm.py` | `LLMClient` ABC (`complete(system,user,schema)` -> validated Pydantic). Includes `FakeLLMClient` (test-registered responses) and `DemoLLMClient` (deterministic structured outputs by schema). Provider selection/factory lives here. |

### Agent pipeline (`backend/app/agents/`)
| Path | Key responsibility |
|---|---|
| `agents/state.py` | `AgentState` dataclass passed through pipeline (messages, intent, plan, tool results, retrieval, draft/final reply, escalation, memory fields). |
| `agents/graph.py` | Pipeline orchestrator: input_guard -> memory -> intent -> supervisor_pass1 -> (threshold escalation) -> knowledge -> action -> composer -> supervisor_pass2 -> output_guard -> post-reply memory update -> enqueue escalation. Also contains `/chat` graph stub behavior used by old flow compatibility. |
| `agents/intent.py` | Structured intent classification (`IntentOutput`) via LLM schema; updates state. |
| `agents/supervisor.py` | Pass 1 plan selection (`answer/tool/clarify/escalate`), Pass 2 verification/force-escalate on unsafe/incomplete outcomes (`SupervisorOutput`). |
| `agents/knowledge.py` | Retrieval step: embeds query, calls hybrid retrieval, stores ranked chunks/citations/confidence in state. |
| `agents/action.py` | Plans/executes business tool calls (order/payment/ticket) via `BusinessClient`; records `ToolResult`s and action evidence. |
| `agents/composer.py` | Builds fact sheet (tool results + KB excerpts + state) and asks LLM for grounded `ComposerOutput`; sets draft reply. |

### Guards (`backend/app/guards/`)
| Path | Key responsibility |
|---|---|
| `guards/input_guard.py` | Input guard: injection-pattern detection + PII redaction/safe handling; can block and set escalation/safe reply path. |
| `guards/output_guard.py` | Output guard: blocks/leaks false-action claims, ungrounded assertions, injection echo, unsafe content; can force fallback/escalation. |
| `guards/templates.py` | Safe fallback/escalation/clarification templates used by composer/guards. |

### Memory (`backend/app/memory/`)
| Path | Key responsibility |
|---|---|
| `memory/entities.py` | Regex/entity extraction (order/payment IDs etc.). |
| `memory/matching.py` | Candidate issue matching / ambiguity logic (semantic/entity/status heuristics). |
| `memory/counters.py` | Repeat-contact/progress counters and thresholds (uses config). |
| `memory/threads.py` | Conversation/thread loading/summarization helpers for prompt context. |
| `memory/service.py` | Orchestrates memory step (`run_memory_service`) and post-reply updates (`post_reply_memory_update`). Non-fatal by design. |

### RAG (`backend/app/rag/`)
| Path | Key responsibility |
|---|---|
| `rag/ingest/parsers.py` | Parse uploaded/seed docs (`.md/.txt/.pdf/.docx`) into text. |
| `rag/ingest/chunker.py` | Chunk parsed text (size/overlap metadata). |
| `rag/ingest/pipeline.py` | Ingest document: parse -> chunk -> embed -> persist chunks/vectors/status. |
| `rag/ingest/seed_docs.py` | Built-in KB seed documents used by seed script. |
| `rag/retrieval.py` | Hybrid retrieval (pgvector semantic + lexical/tsvector) with rank fusion and confidence filtering. |
| `rag/citations.py` | Citation packaging for composer/UI. |

### Handoff/escalation (`backend/app/handoff/`)
| Path | Key responsibility |
|---|---|
| `handoff/package.py` | Builds structured handoff package (customer, issue summary, reason, actions, recommended next step, priority/SLA fields). |
| `handoff/recommend.py` | Recommendation/priority/SLA helpers for escalation package. |
| `handoff/queue.py` | Persists escalation queue item / links conversation/issue; publishes staff escalation event. |

### Integrations and mock business
| Path | Key responsibility |
|---|---|
| `integrations/tool_schemas.py` | Pydantic schemas for tool inputs/outputs used by action layer. |
| `integrations/business_client.py` | Async HTTP client to business API (`/mock/v1` by default): `get_order_status`, `get_payment_status`, `create_ticket` with timeout+retry+fingerprint+action_id. |
| `mock_business/router.py` | Mock `/mock/v1` endpoints (orders/payments/tickets/admin reset) with business-key auth. |
| `mock_business/service.py` | Mock business data access/mutations over `mock_biz` schema. |
| `mock_business/seed.py` | DB seed script: tenant/staff/customers/orders/payments + KB seed ingestion + sample escalation scaffolding. |

### Persistence (`backend/app/db/`)
| Path | Key responsibility |
|---|---|
| `db/session.py` | Async engine/session factory, startup probe, demo DB-down short-circuit marker. |
| `db/models.py` | SQLAlchemy ORM models for main tables (Tenant/Customer/StaffUser/Conversation/Message/MessageEmbedding/Issue/IssueMessage/Action/CaseEvent/Escalation/...). |
| `db/repositories/*.py` | Tenant-scoped data access (conversations/messages/customers/staff/issues/actions/kb/escalations/audit/base). |

### Jobs
| Path | Key responsibility |
|---|---|
| `jobs/sla_sweeper.py` | Periodic SLA escalation sweep (APScheduler interval). |
| `jobs/retention.py` | Retention cleanup/anonymization job (scheduled). |

## 5. Database model (high level)

Main schema (Alembic migrations): `tenants`, `customers`, `staff_users`, `conversations`, `messages`, `message_embeddings` (vector), `issues`, `issue_messages`, `actions`, `case_events`, `escalations`, `kb_documents`, `kb_chunks` (vector + text search), audit/support tables.  
Business mock schema: `mock_biz.orders`, `mock_biz.payments`, `mock_biz.tickets` (and related seed data).

Migration files:
- `backend/migrations/env.py` — Alembic async env, uses app settings/metadata.
- `backend/migrations/versions/001_initial_schema.py` — base schema.
- `backend/migrations/versions/002_p5_memory_fields.py` — memory/progress/SLA related additions.

## 6. Frontend (Next.js) — file map and behavior

### Config
| Path | What it does |
|---|---|
| `frontend/package.json` | Scripts (`dev/build/start/lint/type-check/test/test:watch/test:e2e`) and deps (Next 15/React 19/TanStack Query/Zustand/Tailwind/Radix/Recharts etc.). |
| `frontend/next.config.ts` | Rewrites `/api/:path*` to backend; disables TS/ESLint build ignore. |
| `frontend/tsconfig.json` | Strict TS, `@/*` alias. |
| `frontend/tailwind.config.ts` | Token-aligned theme, dark mode by `[data-theme='dark']`. |
| `frontend/postcss.config.mjs` | Tailwind/autoprefixer. |
| `frontend/vitest.config.ts` | Vitest unit tests (`src/**/*.{test,spec}`), node env. |
| `frontend/playwright.config.ts` | Playwright e2e (`e2e/*`), starts `pnpm dev`. |
| `frontend/Dockerfile` | Dev image (`pnpm dev`). |
| `frontend/src/types/api.d.ts` | **Generated** OpenAPI types (do not hand-edit). |

### App routes (App Router)
| Path | What it does |
|---|---|
| `src/app/layout.tsx` | Root layout + providers (ThemeProvider, QueryProvider, ErrorBoundary). |
| `src/app/page.tsx` | Redirect `/` -> `/login`. |
| `src/app/login/page.tsx` | Customer/staff login tabs; posts to auth endpoints; redirects on success. |
| `src/app/customer/page.tsx` | Customer chat shell: auth guard, conversation list/create, message pane, SSE stream hookup, escalation-aware polling. |
| `src/app/staff/page.tsx` | Staff escalation console: auth guard, queue filters, claim/resolve/reply actions. |
| `src/app/admin/metrics/page.tsx` | Metrics tiles from `/api/admin/metrics`. |
| `src/app/admin/eval/page.tsx` | Eval summary table from `/api/admin/eval/summary`. |
| `src/app/admin/kb/page.tsx` | KB list/upload (multipart) and status display. |
| `src/app/not-found.tsx` | 404 page. |
| `src/app/globals.css` | Tailwind base + tokens import + app-level styles. |
| `src/styles/tokens.css` | Design tokens (colors/spacing/radius/focus etc.), light/dark. |

### Components/hooks/lib/store
| Path | What it does |
|---|---|
| `components/chat/*` | ChatWindow, ConversationList, MessageBubble/Input, SourceReferences, EscalationCard. |
| `components/staff/*` | EscalationQueue, HandoffCard. |
| `components/common/*` | ErrorBoundary, QueryProvider, ThemeProvider/Toggle, StaffHeader. |
| `hooks/useAuthGuard.ts` | Calls `/api/auth/me`; redirects to `/login` on missing/wrong audience. |
| `hooks/useConversation.ts` | TanStack Query hooks for conversations/messages/create/send. |
| `hooks/useStream.ts` | EventSource lifecycle; applies token/message/done events to Zustand store; invalidates queries. |
| `lib/api-client.ts` | Small fetch wrapper (used by some code paths). |
| `lib/sse.ts` | `subscribeToConversation()` EventSource wrapper parsing SSE JSON payloads. |
| `stores/chatStore.ts` | Zustand UI state: active conversation, message map, streaming buffer/status. |
| `stores/index.ts` | Store exports. |

### Frontend tests
| Path | What it does |
|---|---|
| `src/lib/__tests__/api-client.test.ts` | API client unit tests. |
| `src/stores/__tests__/chatStore.test.ts` | Zustand store unit tests. |
| `e2e/smoke.spec.ts` | Playwright smoke flow. |

## 7. End-to-end flows

### A) Customer chat flow
1. User logs in via `/login` -> `POST /api/auth/customer/verify` -> cookie set.
2. Customer page loads conversations (`GET /api/conversations`) and messages (`GET /api/conversations/{id}/messages`).
3. Sending message: UI opens SSE (`GET /api/conversations/{id}/stream`) and POSTs message (`POST /api/conversations/{id}/messages`, 202).
4. Backend stores redacted message, schedules graph task.
5. Graph runs: input guard -> memory -> intent -> supervisor pass1 -> (knowledge/action) -> composer -> supervisor pass2 -> output guard -> memory post-update -> escalation enqueue (if needed).
6. Graph publishes SSE `token`/`message`/`done` events; UI renders streaming/final reply, sources, escalation card.
7. Staff replies (if escalated) are persisted and published to same conversation SSE channel.

### B) Escalation/staff flow
1. Graph/supervisor decides `escalate` (policy/risk/repeat/no-progress/tool failure/manual request paths).
2. Handoff package built (`handoff/package.py`) and escalation queued/persisted (`handoff/queue.py`).
3. Staff console polls `GET /api/staff/escalations?status=...`; can claim/resolve/reply.
4. Reply endpoint stores staff message and emits SSE event so customer thread updates.

### C) RAG/KB flow
1. Admin uploads KB doc (`POST /api/kb/documents`, multipart) -> stored, ingestion scheduled.
2. Ingestion parses/chunks/embeds and writes `kb_documents`/`kb_chunks`.
3. Knowledge agent embeds user query and runs hybrid retrieval; citations returned to composer/UI.

## 8. Install / run / verify (Windows-friendly)

### Prerequisites (observed on this machine)
- Python 3.12.x (`python`), `uv` installed.
- Node.js + npm installed.
- Docker Desktop installed.
- `pnpm` may be missing; Makefile expects it. Use `corepack pnpm` or `npx pnpm`.

### One-time setup
```powershell
# from repo root
Copy-Item .env.example .env -Force

# backend deps (uses uv.lock/pyproject)
cd backend
uv sync --extra dev

# frontend deps
cd ..\frontend
npm install -g pnpm   # optional if you want pnpm globally
pnpm install         # or: npx -y pnpm@9.15.4 install
```

### Run full stack with Docker (recommended)
```powershell
# repo root
docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.mock_business.seed
```
Open:
- Frontend: http://localhost:3000
- Backend docs: http://localhost:8000/docs
- Health: http://localhost:8000/healthz

### Run locally (without Docker for app processes)
```powershell
# terminal 1: DB only
docker compose up -d db

# terminal 2: backend
cd backend
uv run alembic upgrade head
uv run python -m app.mock_business.seed
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# terminal 3: frontend
cd frontend
pnpm dev
```

## 9. Tests / lint / eval commands

```powershell
# backend tests
cd backend
uv run pytest tests/ -v --tb=short

# frontend type-check/lint/tests
cd ..\frontend
pnpm type-check
pnpm lint
pnpm test

# e2e (needs app running)
pnpm test:e2e

# eval harness (backend)
cd ..\backend
uv run python -m eval.run_eval --report-dir eval_reports

# API types (needs backend running at :8000)
cd ..\frontend
pnpm exec openapi-typescript http://localhost:8000/openapi.json -o src/types/api.d.ts
```

Makefile equivalents (requires `make`, `uv`, `pnpm` on PATH): `make up`, `make migrate`, `make seed`, `make test`, `make lint`, `make eval`, `make health`.

## 10. Auth/demo credentials
From `README.md` / seed:
- Customer: `alice@example.com` / `1234` (or codes from `seed/customers.json`)
- Customer: `bob@example.com` / `5678`
- Staff: `agent@resolveai.demo` / `staffpass`
- Supervisor: `supervisor@resolveai.demo` / `staffpass`
- Admin: `admin@resolveai.demo` / `adminpass`

## 11. Safety/consistency rules (must preserve)
- No hard-coded thresholds outside `backend/app/config.py`.
- No `datetime.now()`; use `app.core.clock.now()/today()`.
- LLM outputs must be Pydantic-validated structured outputs.
- Customer/assistant/staff-facing assistant replies must be guarded (input guard + composer + output guard; no ungrounded action claims).
- Tool/action claims must be backed by same-turn tool results.
- No PII/secrets in logs; never commit secrets.
- Do not hand-edit `frontend/src/types/api.d.ts`.

## 12. Known gaps / risks observed (for follow-up)
- `docs/SPEC.md` is referenced by rules/README but missing; `docs/DECISIONS.md` is the only decision record present.
- `backend/app/deps.py` has a demo fallback path that can return a demo customer when auth/DB fails (convenient for demo, risky if misused outside demo).
- `slowapi` is declared but rate limiting is not visibly wired in `main.py`.
- Some config names/defaults differ between README/.env.example/comments and `config.py` (source of truth is `config.py`).
- `langgraph` is declared but runtime graph is a custom async pipeline (documented in DECISIONS).
- Frontend has some duplicated fetch logic and local interfaces instead of generated API types.
- Root contains many generated/runtime artifacts (`backend/.venv`, `frontend/node_modules`, `frontend/.next`, caches, `__pycache__`) which make naive file scans noisy.

## 13. Quick file-count sanity (source-focused)
- Backend source: `backend/app` Python modules (agents/api/core/db/guards/handoff/integrations/jobs/memory/mock_business/rag).
- Backend tests: `backend/tests/test_*.py` (16 files).
- Eval: `backend/eval/*.py` + `backend/eval_reports/*`.
- Frontend source: `frontend/src/app`, `components`, `hooks`, `lib`, `stores`, `styles`, `types`.
- Frontend tests: 2 vitest unit tests + 1 Playwright smoke spec.
