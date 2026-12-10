"""
Database seed script for demo data - SPEC.md section 13.
Run via: make seed  (docker compose exec backend python -m app.mock_business.seed)
Loads customers, orders, payments, refunds and tickets into the mock_biz schema.
Also creates the default tenant, staff/customer accounts, KB documents, and a sample escalation.
Idempotent: safe to run repeatedly.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

# Allow running as a module
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.rag.ingest.seed_docs import SEED_DOCUMENTS

SEED_DIR = Path("/seed")  # mounted in Docker; fallback to local
if not SEED_DIR.exists():
    SEED_DIR = Path(__file__).parent.parent.parent.parent / "seed"


DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://resolveai:resolveai@localhost:5432/resolveai",
)

TENANT_ID = "00000000-0000-0000-0000-000000000001"


def _load(name: str) -> list[dict]:
    path = SEED_DIR / name
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


async def seed() -> None:
    engine = create_async_engine(DATABASE_URL, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        # 1. Tenant
        await session.execute(
            text("""
                INSERT INTO tenants (id, name) VALUES (:id, :name)
                ON CONFLICT (id) DO NOTHING
            """),
            {"id": TENANT_ID, "name": "ResolveAI Demo"},
        )

        # 2. Staff users
        staff = [
            {"id": "10000000-0000-0000-0000-000000000001", "email": "agent@resolveai.demo",
             "display_name": "Demo Agent", "role": "agent", "password_hash": hash_password("staffpass")},
            {"id": "10000000-0000-0000-0000-000000000002", "email": "supervisor@resolveai.demo",
             "display_name": "Demo Supervisor", "role": "supervisor", "password_hash": hash_password("staffpass")},
            {"id": "10000000-0000-0000-0000-000000000003", "email": "admin@resolveai.demo",
             "display_name": "Demo Admin", "role": "admin", "password_hash": hash_password("adminpass")},
            {"id": "10000000-0000-0000-0000-000000000004", "email": "staff@company.com",
             "display_name": "Support Staff", "role": "agent", "password_hash": hash_password("staffpass")},
        ]
        for s in staff:
            await session.execute(
                text("""
                    INSERT INTO staff_users (id, tenant_id, email, display_name, role, password_hash)
                    VALUES (:id, :tenant_id, :email, :display_name, :role, :password_hash)
                    ON CONFLICT (email) DO UPDATE
                    SET display_name = EXCLUDED.display_name, password_hash = EXCLUDED.password_hash
                """),
                {**s, "tenant_id": TENANT_ID},
            )
        print(f"Seeded {len(staff)} staff users")

        # 3. Customers
        customers = _load("customers.json")
        cust_id_map: dict[str, str] = {}
        for c in customers:
            cust_id_map[c["email"]] = c["id"]
            await session.execute(
                text("""
                    INSERT INTO customers (id, tenant_id, email, display_name, verification_secret_hash)
                    VALUES (:id, :tenant_id, :email, :display_name, :hash)
                    ON CONFLICT (tenant_id, email) DO UPDATE
                    SET display_name = EXCLUDED.display_name,
                        verification_secret_hash = EXCLUDED.verification_secret_hash
                """),
                {
                    "id": c["id"],
                    "tenant_id": TENANT_ID,
                    "email": c["email"],
                    "display_name": c["display_name"],
                    "hash": hash_password(c["verification_code"]),
                },
            )

        demo_cust_id = "aaaaaaaa-0000-0000-0000-000000000001"
        cust_id_map["you@example.com"] = demo_cust_id
        await session.execute(
            text("""
                INSERT INTO customers (id, tenant_id, email, display_name, verification_secret_hash)
                VALUES (:id, :tenant_id, :email, :display_name, :hash)
                ON CONFLICT (tenant_id, email) DO UPDATE
                SET display_name = EXCLUDED.display_name,
                    verification_secret_hash = EXCLUDED.verification_secret_hash
            """),
            {
                "id": demo_cust_id,
                "tenant_id": TENANT_ID,
                "email": "you@example.com",
                "display_name": "Demo Customer",
                "hash": hash_password("secret123"),
            },
        )
        print(f"Seeded {len(customers) + 1} customers")

        # 4. Orders
        orders = _load("orders.json")
        for o in orders:
            await session.execute(
                text("""
                    INSERT INTO mock_biz.orders
                        (order_id, customer_email, status, items, total, placed_at, eta,
                         carrier, tracking_id, shipping_address, tracking_events,
                         delivered_at, cancelled_at, cancel_reason)
                    VALUES
                        (:order_id, :customer_email, :status, CAST(:items AS jsonb), :total,
                         :placed_at, :eta, :carrier, :tracking_id,
                         CAST(:shipping_address AS jsonb), CAST(:tracking_events AS jsonb),
                         :delivered_at, :cancelled_at, :cancel_reason)
                    ON CONFLICT (order_id) DO UPDATE SET
                        customer_email = EXCLUDED.customer_email,
                        status = EXCLUDED.status,
                        items = EXCLUDED.items,
                        total = EXCLUDED.total,
                        placed_at = EXCLUDED.placed_at,
                        eta = EXCLUDED.eta,
                        carrier = EXCLUDED.carrier,
                        tracking_id = EXCLUDED.tracking_id,
                        shipping_address = EXCLUDED.shipping_address,
                        tracking_events = EXCLUDED.tracking_events,
                        delivered_at = EXCLUDED.delivered_at,
                        cancelled_at = EXCLUDED.cancelled_at,
                        cancel_reason = EXCLUDED.cancel_reason
                """),
                {
                    "order_id": o["order_id"],
                    "customer_email": o["customer_email"],
                    "status": o["status"],
                    "items": json.dumps(o["items"]),
                    "total": o["total"],
                    "placed_at": _ts(o.get("placed_at")),
                    "eta": date.fromisoformat(o["eta"]) if o.get("eta") else None,
                    "carrier": o.get("carrier"),
                    "tracking_id": o.get("tracking_id"),
                    "shipping_address": json.dumps(o.get("shipping_address") or {}),
                    "tracking_events": json.dumps(o.get("tracking_events") or []),
                    "delivered_at": _ts(o.get("delivered_at")),
                    "cancelled_at": _ts(o.get("cancelled_at")),
                    "cancel_reason": o.get("cancel_reason"),
                },
            )
        print(f"Seeded {len(orders)} orders")

        # 5. Payments
        payments = _load("payments.json")
        for p in payments:
            await session.execute(
                text("""
                    INSERT INTO mock_biz.payments
                        (payment_id, order_id, customer_email, amount, status,
                         method, gateway_ref, refunded_amount, updated_at)
                    VALUES
                        (:payment_id, :order_id, :customer_email, :amount, :status,
                         :method, :gateway_ref, :refunded_amount, :updated_at)
                    ON CONFLICT (payment_id) DO UPDATE SET
                        order_id = EXCLUDED.order_id,
                        customer_email = EXCLUDED.customer_email,
                        amount = EXCLUDED.amount,
                        status = EXCLUDED.status,
                        method = EXCLUDED.method,
                        gateway_ref = EXCLUDED.gateway_ref,
                        refunded_amount = EXCLUDED.refunded_amount,
                        updated_at = EXCLUDED.updated_at
                """),
                {
                    "payment_id": p["payment_id"],
                    "order_id": p["order_id"],
                    "customer_email": p["customer_email"],
                    "amount": p["amount"],
                    "status": p["status"],
                    "method": p.get("method"),
                    "gateway_ref": p.get("gateway_ref"),
                    "refunded_amount": p.get("refunded_amount", 0),
                    "updated_at": _ts(p.get("updated_at")),
                },
            )
        print(f"Seeded {len(payments)} payments")

        # 6. Refunds
        refunds = _load("refunds.json")
        for r in refunds:
            await session.execute(
                text("""
                    INSERT INTO mock_biz.refunds
                        (refund_id, payment_id, order_id, customer_email, amount, status,
                         reason, method, requested_at, updated_at, eta_date, idempotency_key)
                    VALUES
                        (:refund_id, :payment_id, :order_id, :customer_email, :amount, :status,
                         :reason, :method, :requested_at, :updated_at, :eta_date, :idempotency_key)
                    ON CONFLICT (refund_id) DO UPDATE SET
                        payment_id = EXCLUDED.payment_id,
                        order_id = EXCLUDED.order_id,
                        customer_email = EXCLUDED.customer_email,
                        amount = EXCLUDED.amount,
                        status = EXCLUDED.status,
                        reason = EXCLUDED.reason,
                        method = EXCLUDED.method,
                        requested_at = EXCLUDED.requested_at,
                        updated_at = EXCLUDED.updated_at,
                        eta_date = EXCLUDED.eta_date,
                        idempotency_key = EXCLUDED.idempotency_key
                """),
                {
                    "refund_id": r["refund_id"],
                    "payment_id": r["payment_id"],
                    "order_id": r["order_id"],
                    "customer_email": r["customer_email"],
                    "amount": r["amount"],
                    "status": r["status"],
                    "reason": r.get("reason"),
                    "method": r.get("method"),
                    "requested_at": _ts(r.get("requested_at")),
                    "updated_at": _ts(r.get("updated_at")),
                    "eta_date": date.fromisoformat(r["eta_date"]) if r.get("eta_date") else None,
                    "idempotency_key": r.get("idempotency_key"),
                },
            )
        print(f"Seeded {len(refunds)} refunds")

        # 7. Tickets
        tickets = _load("tickets.json")
        for t in tickets:
            await session.execute(
                text("""
                    INSERT INTO mock_biz.tickets
                        (ticket_id, customer_email, subject, category, priority, body,
                         status, linked_order_id, idempotency_key, created_at,
                         updated_at, resolved_at, resolution_note)
                    VALUES
                        (:ticket_id, :customer_email, :subject, :category, :priority, :body,
                         :status, :linked_order_id, :idempotency_key, :created_at,
                         :updated_at, :resolved_at, :resolution_note)
                    ON CONFLICT (ticket_id) DO UPDATE SET
                        customer_email = EXCLUDED.customer_email,
                        subject = EXCLUDED.subject,
                        category = EXCLUDED.category,
                        priority = EXCLUDED.priority,
                        body = EXCLUDED.body,
                        status = EXCLUDED.status,
                        linked_order_id = EXCLUDED.linked_order_id,
                        idempotency_key = EXCLUDED.idempotency_key,
                        created_at = EXCLUDED.created_at,
                        updated_at = EXCLUDED.updated_at,
                        resolved_at = EXCLUDED.resolved_at,
                        resolution_note = EXCLUDED.resolution_note
                """),
                {
                    "ticket_id": t["ticket_id"],
                    "customer_email": t["customer_email"],
                    "subject": t["subject"],
                    "category": t["category"],
                    "priority": t["priority"],
                    "body": t["body"],
                    "status": t["status"],
                    "linked_order_id": t.get("linked_order_id"),
                    "idempotency_key": t.get("idempotency_key"),
                    "created_at": _ts(t.get("created_at")),
                    "updated_at": _ts(t.get("updated_at")),
                    "resolved_at": _ts(t.get("resolved_at")),
                    "resolution_note": t.get("resolution_note"),
                },
            )
        print(f"Seeded {len(tickets)} tickets")

        # 8. Knowledge base documents (deterministic ids, replace-by-source-path)
        from app.core.embeddings import get_embedding_client
        from app.rag.ingest.chunker import chunk_text
        from app.rag.ingest.parsers import parse_document

        embedder = get_embedding_client()
        for doc in SEED_DOCUMENTS:
            doc_id = uuid.uuid5(uuid.NAMESPACE_URL, f"resolveai-kb:{doc['filename']}")
            await session.execute(
                text("""
                    DELETE FROM kb_chunks
                    WHERE document_id IN (
                        SELECT id FROM kb_documents WHERE source_path = :path
                    )
                """),
                {"path": doc["filename"]},
            )
            await session.execute(
                text("DELETE FROM kb_documents WHERE source_path = :path"),
                {"path": doc["filename"]},
            )
            await session.execute(
                text("""
                    INSERT INTO kb_documents (id, tenant_id, title, doc_type, status, source_path, processed_at)
                    VALUES (:id, :tenant_id, :title, :doc_type, 'ready', :source_path, now())
                """),
                {
                    "id": doc_id,
                    "tenant_id": TENANT_ID,
                    "title": doc["title"],
                    "doc_type": doc["doc_type"],
                    "source_path": doc["filename"],
                },
            )
            parsed = parse_document(doc["content"].encode("utf-8"), doc["filename"])
            chunks = chunk_text(parsed, doc_metadata={"source": doc["filename"]})
            embeddings = await embedder.embed([c.text for c in chunks]) if chunks else []
            for ch, emb in zip(chunks, embeddings):
                vec_str = f"[{','.join(str(x) for x in emb)}]"
                await session.execute(
                    text("""
                        INSERT INTO kb_chunks (id, document_id, tenant_id, chunk_index, content, embedding, metadata)
                        VALUES (:id, :document_id, :tenant_id, :idx, :content, CAST(:embedding AS vector), CAST(:metadata AS jsonb))
                    """),
                    {
                        "id": uuid.uuid5(doc_id, f"chunk-{ch.index}"),
                        "document_id": doc_id,
                        "tenant_id": TENANT_ID,
                        "idx": ch.index,
                        "content": ch.text,
                        "embedding": vec_str,
                        "metadata": json.dumps(ch.metadata),
                    },
                )
        print(f"Seeded {len(SEED_DOCUMENTS)} KB documents")

        # 9. Sample escalation (deterministic id; Alice's delayed refund for ORD-20004)
        alice_id = cust_id_map.get("alice@example.com", demo_cust_id)
        issue_id = uuid.uuid5(uuid.NAMESPACE_URL, "resolveai-demo:issue:alice-refund")
        escalation_id = uuid.uuid5(uuid.NAMESPACE_URL, "resolveai-demo:escalation:alice-refund")

        await session.execute(
            text("""
                INSERT INTO issues
                    (id, tenant_id, customer_id, summary, status, contact_count, progress_score, priority_score)
                VALUES
                    (:id, :tenant_id, :customer_id, :summary, 'escalated', 3, 0.25, 0.85)
                ON CONFLICT (id) DO UPDATE SET
                    summary = EXCLUDED.summary,
                    status = EXCLUDED.status,
                    contact_count = EXCLUDED.contact_count,
                    progress_score = EXCLUDED.progress_score,
                    priority_score = EXCLUDED.priority_score
            """),
            {
                "id": issue_id,
                "tenant_id": TENANT_ID,
                "customer_id": alice_id,
                "summary": "Delayed refund for order ORD-20004",
            },
        )

        sample_handoff = {
            "customer_id": str(alice_id),
            "customer_email": "alice@example.com",
            "issue_id": str(issue_id),
            "issue_summary": "Delayed refund for order ORD-20004",
            "contact_count": 3,
            "progress_score": 0.25,
            "escalate_reason": "Customer expressed repeated frustration regarding delayed refund",
            "conversation_history": [
                {"role": "customer", "content": "Where is my refund for ORD-20004 (refund RFD-1008)?"},
                {"role": "assistant", "content": "I see your return was received. The refund is processing."},
                {"role": "customer", "content": "It has been over a week! Can I speak to a human supervisor?"},
            ],
            "recommended_next_step": "Check refund RFD-1008 against payment PAY-1004 and issue manual credit if required",
            "priority": "high",
            "risk_score": 0.85,
            "handoff_at": "2026-11-23T12:00:00Z",
        }

        await session.execute(
            text("""
                INSERT INTO escalations (id, tenant_id, customer_id, issue_id, reason, handoff_package, status)
                VALUES (:id, :tenant_id, :customer_id, :issue_id, :reason, CAST(:handoff_package AS jsonb), 'queued')
                ON CONFLICT (id) DO UPDATE SET
                    reason = EXCLUDED.reason,
                    handoff_package = EXCLUDED.handoff_package
            """),
            {
                "id": escalation_id,
                "tenant_id": TENANT_ID,
                "customer_id": alice_id,
                "issue_id": issue_id,
                "reason": "Customer requested human supervisor after repeated contact",
                "handoff_package": json.dumps(sample_handoff),
            },
        )
        print("Seeded sample demo escalation for staff console")

        await session.commit()
        print("Seed complete.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
