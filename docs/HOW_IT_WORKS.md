# ResolveAI — Simple Guide

Last updated: 2026-12-06

This document explains the project in plain language: what it is, what the AI
does, which agents and tools it uses, how to run it, and what customers, staff,
and admins can do.

---

## 1. What is this project?

ResolveAI is a **demo AI customer-support assistant for an online store**.

A customer logs in and chats. The AI can:

- answer questions from the store's help documents (FAQ, policies, catalog),
- look up that customer's orders, payments, refunds, and shipment tracking,
- take actions: open a ticket, request a refund, cancel an order, or change a
  shipping address (only when the rules allow it),
- hand the conversation to a human when it is unsure or the request is too big.

Staff open a console to see escalations and support tickets and resolve them.
Admins manage the help documents and look at metrics and evaluation results.

It is **not a real store**. All orders and customers are demo data.

---

## 2. What it looks like to each person

### Customer (`/customer`)
1. Go to `/login` and sign in as a customer (email + secret).
2. Open the chat at `/customer`.
3. Ask things like:
   - "Where is my order ORD-20008?"
   - "What is the status of my refund RFD-1008?"
   - "Cancel my order ORD-20020."
   - "Change the shipping address for ORD-20020 to 22 Park Street, Kolkata, 700016."
   - "I want a refund for ORD-20021, it arrived damaged."
4. Read the answer. If the request needs a human, it is escalated to staff.

### Staff (`/staff`)
1. Sign in with a staff account.
2. Open `/staff`.
3. See escalations and tickets. Pick one, read the conversation summary, take
   action, and mark it resolved.

### Admin (`/admin/...`)
- `/admin/kb` — upload or delete help documents.
- `/admin/metrics` — usage numbers.
- `/admin/eval` — run and view the scenario evaluation.

---

## 3. How a message flows (simple picture)

```
Customer types a message
        |
        v
Intent agent        -> what does the customer want?
        |
        v
Supervisor          -> answer from help docs, use a tool, or escalate?
        |
        +--> Knowledge (RAG)  -> searches help documents
        |
        +--> Action agent     -> calls store tools (orders, refunds, etc.)
        |
        v
Composer            -> writes a polite reply
        |
        v
Output guard        -> checks every claim against this turn's tool results
        |
        v
Customer sees the reply
```

Key safety rule: the AI may only say "I cancelled your order" if the cancel
tool actually succeeded in the same turn. If it cannot prove a claim, the guard
blocks the reply and a safe fallback is shown instead.

---

## 4. Agents in the pipeline

The code lives in `backend/app/agents/`.

| Agent | File | Simple job |
|---|---|---|
| Intent | `intent.py` | Understands the request (order, refund, tracking, cancel, address, complaint, escalation…) |
| Supervisor | `supervisor.py` | Decides the route: help docs, a tool, clarification, or escalation |
| Knowledge (RAG) | `knowledge.py` | Searches the help documents and returns sources |
| Action | `action.py` | Picks and runs one store tool, then stores the result |
| Composer | `composer.py` | Turns facts into a friendly customer reply |
| Output guard | `../guards/output_guard.py` | Blocks unverified claims and unsafe text |
| Graph | `graph.py` | Runs the steps in order |

The LLM is Groq `openai/gpt-oss-120b`. Every LLM answer is a **structured
object** checked by Pydantic, not free text. If no API key is set, a
deterministic demo LLM is used so the app still works offline.

---

## 5. Tools the AI can call

The AI can call exactly these tools (8 real tools + "none"):

| Tool | What it does | Rules |
|---|---|---|
| `get_order_status` | Look up an order by `ORD-...` | Only the customer's own order |
| `get_payment_status` | Look up a payment by `PAY-...` or order | Only the customer's own payment |
| `get_refund_status` | Look up a refund by `RFD-...` or order | Only the customer's own refund |
| `get_shipment_tracking` | Show tracking events for an order | Only the customer's own order |
| `create_ticket` | Open a support ticket | Reuses/updates where sensible |
| `create_refund` | Request a refund | Delivered orders, within 30 days, full amount only; above ₹5,000 needs human approval |
| `cancel_order` | Cancel before shipping | Status must be `confirmed`/`processing`, within 72 hours |
| `update_shipping_address` | Change address before shipping | Status must be `confirmed`/`processing`, within 72 hours |

Thresholds are **not hard-coded** in the agents. They live in
`backend/app/config.py`:

- `REFUND_WINDOW_DAYS = 30`
- `AUTO_REFUND_MAX_AMOUNT = 5000`
- `REFUND_PROCESSING_DAYS = 7`
- `CANCEL_WINDOW_HOURS = 72`
- `ADDRESS_CHANGE_WINDOW_HOURS = 72`
- `TRACKING_EVENTS_LIMIT = 5`

The store side is a mock API under `/mock/v1` (`backend/app/mock_business/`).
It can run against Postgres or an in-memory demo store if the DB is down.

---

## 6. Demo data you can try

Seeded into the database (see `seed/*.json`):

- 8 customers in `seed/customers.json` (the database also has an older demo user)
- 21 orders (`ORD-20001` … `ORD-20021`)
- 22 payments (`PAY-1001` … `PAY-1022`)
- 8 seeded refunds (`RFD-1001` … `RFD-1008`), plus any you create
- 6 tickets (`TCK-1001` … `TCK-1006`)
- 8 help documents (FAQ, shipping, returns, warranty, cancellation, address,
  product catalog)

Good examples:

| Ask | Why |
|---|---|
| "Where is ORD-20008?" | Bob's order is shipped with tracking events |
| "Refund status RFD-1008?" | Alice's phone-case refund is in `requested` |
| "Cancel ORD-20020" | Alice's order is still `confirmed` and inside 72h |
| "Change address for ORD-20020 to …" | Same order, allowed before shipping |
| "Refund ORD-20021" | ₹18,999 delivered order → refund is created but needs approval |

> The demo data can be changed by using the app. Re-running the seed restores
> the JSON-defined rows, but extra refunds/tickets you created stay.

---

## 7. Login accounts

Customers (email / secret):

| Email | Secret |
|---|---|
| `alice@example.com` | `ALICE123` |
| `bob@example.com` | `BOB456` |
| `carol@example.com` | `CAROL789` |
| `dave@example.com` | `DAVE012` |
| `eve@example.com` | `EVE345` |
| `farah@example.com` | `FARAH678` |
| `gaurav@example.com` | `GAURAV901` |
| `heena@example.com` | `HEENA234` |

Staff / admin:

| Email | Password | Role |
|---|---|---|
| `agent@resolveai.demo` | `staffpass` | agent |
| `supervisor@resolveai.demo` | `staffpass` | supervisor |
| `admin@resolveai.demo` | `adminpass` | admin |

These are demo credentials only.

---

## 8. How to run it

### Fastest way (everything in Docker)

Requires Docker Desktop.

```powershell
docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.mock_business.seed
```

Open http://localhost:3000

### Local development (how it is currently run here)

Requires Docker, Python 3.12 with `uv`, Node with `pnpm`.

1. Start only the database:

   ```powershell
   docker compose up -d db
   ```

2. Set up the backend:

   ```powershell
   cd backend
   uv sync
   uv run python -m alembic upgrade head
   uv run python -m app.mock_business.seed
   uv run python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

3. In a second terminal, start the frontend:

   ```powershell
   cd frontend
   pnpm install
   pnpm dev
   ```

4. Open http://localhost:3000

The backend uses the root `.env`. Copy `.env.example` to `.env` if it does not
exist and add your keys. The frontend sends `/api/*` to
`BACKEND_URL` (default `http://localhost:8000`).

### Useful commands (from the repo root)

```powershell
make test          # backend + frontend tests
make seed-local    # seed using local Python
make eval          # run the scenario evaluation
make api-types     # regenerate frontend API types
```

On Windows without `make`, run the underlying commands directly (shown above).

---

## 9. What I changed in this round

Goal: make the demo feel real and let the AI do more than look up orders.

1. **Realistic demo data** — wrote `seed/customers.json`, `orders.json`,
   `payments.json`, `refunds.json`, `tickets.json`; rewrote the seeder to be
   idempotent (safe to run twice) and to load all of them.
2. **Database migration 003** — added a `refunds` table and richer order,
   payment, and ticket fields (shipping address, tracking events, delivery and
   cancellation details, refund method/gateway reference, ticket resolution).
3. **Five new agent tools/endpoints** — refund status, shipment tracking,
   create refund, cancel order, update shipping address.
4. **Safer replies** — the output guard now checks claims per action: a refund
   claim needs the refund tool, a cancel claim needs the cancel tool, an
   address claim needs the address tool.
5. **Better routing** — intent and supervisor prompts now recognize tracking,
   cancellation, and address-change requests and ask for missing IDs or
   addresses instead of guessing.
6. **Help documents** — added warranty, cancellation, address-change, and
   product-catalog docs, and updated the FAQ.
7. **Scenario file** — fixed IDs to point at the new demo orders/payments and
   added scenarios for the new tools.
8. **Tests** — added `backend/tests/test_tools.py` covering the planner, the
   guard, refund/cancel/address rules, and seed integrity.

### Verification done

- Backend tests: **191 passed, 2 skipped**, 1 known environment-only failure
  (`sentence_transformers` is installed locally, so an offline-fallback test
  that expects the fake embedder fails here). All new tests pass.
- Migration applied and the seed was run twice; row counts stayed stable:
  `orders 21`, `payments 22`, `refunds 8`, `tickets 6`, `kb_documents 8`.
- Live API checks passed:
  - tracking for `ORD-20008` returns events,
  - refund `RFD-1008` returns `requested`,
  - refund for `ORD-20021` is created with `requires_approval: true`,
  - cancel for `ORD-20016` succeeds,
  - address change for `ORD-20020` succeeds.
- Live chat check passed: asking "What is the status of my refund RFD-1008?"
  produced a correct, grounded reply through the full agent pipeline.

---

## 10. Notes and troubleshooting

- **Port 8000 already in use** — an older backend process may still be running.
  Stop it, or start on another port and set `BACKEND_URL` for the frontend.
- **Postgres is up but the backend uses demo mode** — check `DATABASE_URL` in
  the root `.env`.
- **No LLM key** — the app still works using the deterministic demo LLM, but
  replies are simpler.
- **Money rules** — refunds are full-amount only and above ₹5,000 are created
  as `requested` and flagged for human approval rather than paid instantly.
- **Security** — a Groq API key was pasted into a chat during this project.
  Rotate that key and keep the new one only in `.env` (never commit it).

---

## 11. Where things live

```
backend/app/agents/          the pipeline agents
backend/app/guards/          output guard and fallback templates
backend/app/integrations/    tool schemas + store client
backend/app/mock_business/   mock store API, seed, demo data logic
backend/migrations/          database migrations (001, 002, 003)
backend/tests/               pytest suites
seed/                        demo JSON data and scenarios
frontend/src/app/            customer, staff, login, admin pages
docs/                        architecture, decisions, this guide
```
