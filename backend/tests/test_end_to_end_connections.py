"""
End-to-end component connection tests.
Verifies full lifecycle connections across auth, chat, SSE replay,
DemoLLMClient, KB retrieval & upload, MockBusinessService,
staff console (claim/reply/resolve), admin metrics, and SQL schema alignment.
"""
from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.llm import DemoLLMClient, get_llm_client, set_llm_client
from app.core.embeddings import FakeEmbeddingClient, get_embedding_client, set_embedding_client
from app.core.sse import EventBus, event_bus
from app.agents.intent import IntentOutput
from app.agents.supervisor import SupervisorOutput
from app.agents.action import ActionPlan
from app.agents.composer import ComposerOutput
from app.main import app


CSRF = {"X-Requested-With": "resolveai"}


@pytest.fixture(autouse=True)
def reset_singletons():
    set_llm_client(None)
    set_embedding_client(None)
    yield
    set_llm_client(None)
    set_embedding_client(None)


def _failing_session():
    async def _gen():
        sess = AsyncMock()
        sess.execute = AsyncMock(side_effect=ConnectionRefusedError("No postgres in unit test"))
        sess.commit = AsyncMock(side_effect=ConnectionRefusedError("No postgres in unit test"))
        sess.rollback = AsyncMock()
        sess.close = AsyncMock()
        yield sess
    return _gen


# ---------------------------------------------------------------------------
# DemoLLMClient & EmbeddingClient fallback tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_clients_return_demo_fallbacks_when_unconfigured():
    llm = get_llm_client()
    embedder = get_embedding_client()
    assert isinstance(llm, DemoLLMClient)
    assert isinstance(embedder, FakeEmbeddingClient)


@pytest.mark.asyncio
async def test_demo_llm_client_structured_outputs():
    llm = DemoLLMClient()

    intent = await llm.complete("sys", "Where is my order ORD-20001?", IntentOutput)
    assert "order_status" in intent.intents

    sup_tool = await llm.complete(
        "sys",
        "Intents: ['order_status']\nContact count on this issue: 1\nMessage: 'Where is ORD-20001?'",
        SupervisorOutput,
    )
    assert sup_tool.plan == "tool"

    sup_esc = await llm.complete(
        "sys",
        "Sensitive: False\nContact count on this issue: 1\nMessage: 'I want to speak to a human supervisor'",
        SupervisorOutput,
    )
    assert sup_esc.plan == "escalate"

    sup_clarify = await llm.complete(
        "sys",
        "Intents: ['order_status']\nContact count on this issue: 1\nMessage: 'Where is my order?'",
        SupervisorOutput,
    )
    assert sup_clarify.plan == "clarify"

    plan = await llm.complete(
        "sys",
        "Customer intents: order_status\nMessage: 'Where is my order ORD-20001?'\nUrgency: normal",
        ActionPlan,
    )
    assert plan.tool == "get_order_status"
    assert plan.order_id == "ORD-20001"

    pay_plan = await llm.complete(
        "sys",
        "Customer intents: payment_status\nMessage: 'Check payment PAY-1001'\nUrgency: normal",
        ActionPlan,
    )
    assert pay_plan.tool == "get_payment_status"
    assert pay_plan.payment_id == "PAY-1001"

    sup_not_found = await llm.complete(
        "sys",
        "Tool calls: 0 successful, 1 failed\nDraft reply: 'I checked our records, but could not complete the lookup (Order not found).'",
        SupervisorOutput,
    )
    assert sup_not_found.plan == "answer"

    sup_outage = await llm.complete(
        "sys",
        "Tool calls: 0 successful, 1 failed\nDraft reply: 'I checked our records, but could not complete the lookup (Upstream error 503).'",
        SupervisorOutput,
    )
    assert sup_outage.plan == "escalate"

    comp = await llm.complete(
        "sys",
        'Customer message: \'Where is ORD-20001?\'\n\nFact sheet:\nTool result: {"order_id": "ORD-20001", "items": [], "status": "confirmed", "eta": "2026-11-25"}',
        ComposerOutput,
    )
    assert "ORD-20001" in comp.reply
    assert "confirmed" in comp.reply


# ---------------------------------------------------------------------------
# SSE EventBus race-condition replay test
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_event_bus_replays_pending_events_published_before_subscribe():
    bus = EventBus()
    conv_id = f"race-{uuid.uuid4()}"

    # Publish BEFORE subscriber connects
    await bus.publish(conv_id, {"type": "message", "role": "assistant", "content": "Early reply"})
    await bus.publish(conv_id, {"type": "done"})

    received = []
    async for ev in bus.subscribe(conv_id, timeout=1.0):
        received.append(ev)
        if ev.get("type") == "done":
            break

    assert len(received) == 2
    assert received[0]["content"] == "Early reply"
    assert received[1]["type"] == "done"


# ---------------------------------------------------------------------------
# End-to-End DEMO_MODE API flow (Auth -> Chat -> KB RAG -> Escalate -> Staff)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_full_demo_mode_customer_to_staff_flow():
    from app.db.session import get_session

    app.dependency_overrides[get_session] = _failing_session()
    try:
        mock_factory = MagicMock()
        mock_sess = AsyncMock()
        mock_sess.execute = AsyncMock(side_effect=ConnectionRefusedError("No postgres"))
        mock_sess.commit = AsyncMock()
        mock_sess.close = AsyncMock()
        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_sess)
        mock_factory.return_value.__aexit__ = AsyncMock(return_value=None)

        with patch("app.db.session.async_session_factory", mock_factory):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                # 1. Customer login
                r_cust = await client.post(
                    "/auth/customer/verify",
                    json={"email": "alice@example.com", "secret": "1234"},
                    headers=CSRF,
                )
                assert r_cust.status_code == 200
                cust_cookies = r_cust.cookies

                # 2. Create conversation
                r_conv = await client.post("/conversations", cookies=cust_cookies, headers=CSRF)
                assert r_conv.status_code == 201
                conv_id = r_conv.json()["id"]

                # 3. Ask KB policy question (tests HybridRetriever._demo_retrieve + Citation mapping + persistence)
                r_send = await client.post(
                    f"/conversations/{conv_id}/messages",
                    json={"content": "What is your return policy and refund timeline?"},
                    cookies=cust_cookies,
                    headers=CSRF,
                )
                assert r_send.status_code == 202
                await asyncio.sleep(0.15)  # allow graph task to finish

                r_msgs = await client.get(f"/conversations/{conv_id}/messages", cookies=cust_cookies)
                assert r_msgs.status_code == 200
                msgs = r_msgs.json()
                assert len(msgs) >= 2
                assert msgs[-1]["role"] == "assistant"
                assert len(msgs[-1]["sources"]) >= 1
                assert "doc_id" in msgs[-1]["sources"][0]

                # 4. Ask for a human agent (triggers escalation -> _DEMO_ESCALATIONS + SSE)
                r_esc_msg = await client.post(
                    f"/conversations/{conv_id}/messages",
                    json={"content": "Please let me speak to a human supervisor now"},
                    cookies=cust_cookies,
                    headers=CSRF,
                )
                assert r_esc_msg.status_code == 202
                await asyncio.sleep(0.15)

                # 5. Staff login
                r_staff = await client.post(
                    "/auth/staff/login",
                    json={"email": "supervisor@resolveai.demo", "password": "staffpass"},
                    headers=CSRF,
                )
                assert r_staff.status_code == 200
                staff_cookies = r_staff.cookies

                # 6. Staff lists active escalations and finds the newly escalated conversation
                r_queue = await client.get(
                    "/staff/escalations?status=active",
                    cookies=staff_cookies,
                )
                assert r_queue.status_code == 200
                esc_list = r_queue.json()
                matched_esc = next(
                    (e for e in esc_list if e["handoff_package"].get("conversation_id") == conv_id),
                    None,
                )
                assert matched_esc is not None
                assert matched_esc["customer_email"] == "alice@example.com"
                esc_id = matched_esc["id"]

                # 7. Staff claims escalation -> stays in active list
                r_claim = await client.post(
                    f"/staff/escalations/{esc_id}/claim",
                    cookies=staff_cookies,
                    headers=CSRF,
                )
                assert r_claim.status_code == 200
                assert r_claim.json()["status"] == "claimed"

                # Claiming posts a customer-visible staff message into the conversation
                r_after_claim = await client.get(
                    f"/conversations/{conv_id}/messages", cookies=cust_cookies
                )
                assert any(
                    m["role"] == "staff" and "claimed your case" in m["content"]
                    for m in r_after_claim.json()
                )

                r_queue_after_claim = await client.get(
                    "/staff/escalations?status=active",
                    cookies=staff_cookies,
                )
                assert any(e["id"] == esc_id for e in r_queue_after_claim.json())

                # 8. Staff replies directly to customer conversation
                r_reply = await client.post(
                    f"/staff/conversations/{conv_id}/reply",
                    json={"content": "Hi Alice, I am reviewing your case right now."},
                    cookies=staff_cookies,
                    headers=CSRF,
                )
                assert r_reply.status_code == 200

                r_msgs_after_staff = await client.get(
                    f"/conversations/{conv_id}/messages",
                    cookies=cust_cookies,
                )
                assert any(
                    m["role"] == "staff" and "reviewing your case" in m["content"]
                    for m in r_msgs_after_staff.json()
                )

                # 9. Staff resolves escalation
                r_resolve = await client.post(
                    f"/staff/escalations/{esc_id}/resolve",
                    cookies=staff_cookies,
                    headers=CSRF,
                )
                assert r_resolve.status_code == 200

                # 10. KB list & upload (without title query param!)
                r_kb_list = await client.get("/kb/documents", cookies=staff_cookies)
                assert r_kb_list.status_code == 200
                assert len(r_kb_list.json()) >= 4

                r_kb_up = await client.post(
                    "/kb/documents",
                    files={"file": ("warranty_addon.txt", b"Extended 3-year warranty covers accidental drops.", "text/plain")},
                    cookies=staff_cookies,
                    headers=CSRF,
                )
                assert r_kb_up.status_code == 202
                assert r_kb_up.json()["status"] == "ready"

                # 11. Admin metrics reflects live demo activity
                r_metrics = await client.get("/admin/metrics", cookies=staff_cookies)
                assert r_metrics.status_code == 200
                mdata = r_metrics.json()
                assert mdata["total_conversations"] >= 1
                assert mdata["total_escalations"] >= 1
    finally:
        app.dependency_overrides.pop(get_session, None)


# ---------------------------------------------------------------------------
# MockBusinessService DEMO_MODE fallback test
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_mock_business_service_demo_fallback():
    from app.mock_business.service import MockBusinessService

    sess = AsyncMock()
    sess.execute = AsyncMock(side_effect=ConnectionRefusedError("No postgres"))
    svc = MockBusinessService(sess)

    order = await svc.get_order("ORD-20001", "alice@example.com")
    assert order is not None
    assert order["order_id"] == "ORD-20001"
    assert "fingerprint" in order

    # Cross-customer isolation preserved
    assert await svc.get_order("ORD-20001", "bob@example.com") is None

    # Ticket creation + idempotency preserved
    t1 = await svc.create_ticket(
        email="alice@example.com",
        subject="Damaged item",
        category="product",
        priority="high",
        body="Screen cracked",
        linked_order_id="ORD-20001",
        idempotency_key="demo-idem-1",
    )
    t2 = await svc.create_ticket(
        email="alice@example.com",
        subject="Damaged item",
        category="product",
        priority="high",
        body="Screen cracked",
        linked_order_id="ORD-20001",
        idempotency_key="demo-idem-1",
    )
    assert t1["ticket_id"] == t2["ticket_id"]


# ---------------------------------------------------------------------------
# SQL schema alignment verification
# ---------------------------------------------------------------------------

def test_sql_queries_match_migration_schema():
    from pathlib import Path

    root = Path(__file__).parent.parent / "app"
    queue_src = (root / "handoff" / "queue.py").read_text(encoding="utf-8")
    sla_src = (root / "jobs" / "sla_sweeper.py").read_text(encoding="utf-8")
    mem_src = (root / "memory" / "service.py").read_text(encoding="utf-8")
    threads_src = (root / "memory" / "threads.py").read_text(encoding="utf-8")
    seed_src = (root / "mock_business" / "seed.py").read_text(encoding="utf-8")

    # escalations schema has customer_id, NOT conversation_id or priority columns
    assert "customer_id" in queue_src
    assert "(id, tenant_id, conversation_id" not in queue_src
    assert "(id, tenant_id, conversation_id" not in sla_src

    # issues schema uses first_seen_at / last_seen_at and status IN ('open','resolved','escalated')
    assert "first_seen_at" in mem_src
    assert "last_seen_at" in mem_src
    assert "embed_one" in mem_src
    assert "'stalled'" not in sla_src

    # case_events links conversation via payload JSONB
    assert "payload->>'conversation_id'" in mem_src
    assert "payload->>'conversation_id'" in threads_src

    # seed uses kb_documents / kb_chunks (not documents / chunks)
    assert "INSERT INTO kb_documents" in seed_src
    assert "INSERT INTO kb_chunks" in seed_src
