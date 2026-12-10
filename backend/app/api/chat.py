"""
Chat API - SPEC.md sections 8.2, 8.3.

POST   /conversations                       → create conversation
GET    /conversations                       → list customer's conversations
GET    /conversations/{id}                  → get conversation
POST   /conversations/{id}/messages         → send a message (returns 202 + stream URL)
GET    /conversations/{id}/stream           → SSE stream for this conversation
GET    /conversations/{id}/messages         → paginated message history

The message POST stores the customer message, fires the graph (stub in P2),
and returns 202 immediately. The front-end connects to /stream for tokens.
"""
from __future__ import annotations

import asyncio
import uuid
from typing import AsyncGenerator, Optional

from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core import clock
from app.core.sse import event_bus, format_sse
from app.db.repositories.conversations import ConversationRepository
from app.db.repositories.customers import CustomerRepository
from app.db.repositories.messages import MessageRepository
from app.core.pii import mask_pii
from app.deps import CurrentCustomer, DbSession, TenantId

router = APIRouter(prefix="/conversations", tags=["chat"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class ConversationOut(BaseModel):
    id: str
    channel: str
    status: str
    last_message_at: Optional[str]
    created_at: str


class MessageIn(BaseModel):
    content: str


from app.config import settings
from app.errors import NotFoundError, ResolveAIError

_DEMO_CONVERSATIONS: dict[str, dict] = {
    "20000000-0000-0000-0000-000000000099": {
        "id": uuid.UUID("20000000-0000-0000-0000-000000000099"),
        "tenant_id": uuid.UUID("00000000-0000-0000-0000-000000000001"),
        "customer_id": uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001"),
        "channel": "web",
        "status": "escalated",
        "last_message_at": "2026-11-23T12:00:00Z",
        "created_at": "2026-11-23T11:55:00Z",
    }
}
_DEMO_MESSAGES: dict[str, list[dict]] = {
    "20000000-0000-0000-0000-000000000099": [
        {
            "id": uuid.UUID("20000000-0000-0000-0000-000000000101"),
            "conversation_id": uuid.UUID("20000000-0000-0000-0000-000000000099"),
            "seq": 1,
            "role": "customer",
            "content": "Where is my refund for ORD-20002?",
            "content_redacted": "Where is my refund for ORD-20002?",
            "created_at": "2026-11-23T11:55:00Z",
        },
        {
            "id": uuid.UUID("20000000-0000-0000-0000-000000000102"),
            "conversation_id": uuid.UUID("20000000-0000-0000-0000-000000000099"),
            "seq": 2,
            "role": "assistant",
            "content": "I see your return was received. The refund is processing with the bank.",
            "content_redacted": "I see your return was received. The refund is processing with the bank.",
            "created_at": "2026-11-23T11:56:00Z",
        },
        {
            "id": uuid.UUID("20000000-0000-0000-0000-000000000103"),
            "conversation_id": uuid.UUID("20000000-0000-0000-0000-000000000099"),
            "seq": 3,
            "role": "customer",
            "content": "It has been 10 days! Can I speak to a human supervisor?",
            "content_redacted": "It has been 10 days! Can I speak to a human supervisor?",
            "created_at": "2026-11-23T11:59:00Z",
        },
    ]
}


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    seq: int
    role: str
    content: str
    created_at: str
    sources: list[dict] = []
    escalation: Optional[dict] = None


class SendMessageResponse(BaseModel):
    message_id: str
    stream_url: str


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _fmt_dt(dt) -> str:
    if dt is None:
        return None
    if hasattr(dt, "isoformat"):
        return dt.isoformat()
    return str(dt)


def _conv_out(row: dict) -> ConversationOut:
    return ConversationOut(
        id=str(row["id"]),
        channel=row.get("channel", "web"),
        status=row.get("status", "open"),
        last_message_at=_fmt_dt(row.get("last_message_at")),
        created_at=_fmt_dt(row.get("created_at")),
    )


def _msg_out(row: dict) -> MessageOut:
    return MessageOut(
        id=str(row["id"]),
        conversation_id=str(row["conversation_id"]),
        seq=row.get("seq", 1),
        role=row.get("role", "customer"),
        content=row.get("content", ""),
        created_at=_fmt_dt(row.get("created_at")),
        sources=row.get("sources") or [],
        escalation=row.get("escalation"),
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("", status_code=201, response_model=ConversationOut)
async def create_conversation(
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
) -> ConversationOut:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            repo = ConversationRepository(session, tenant_id)
            conv = await repo.create(customer["customer_id"])
            return _conv_out(conv)
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    new_id = uuid.uuid4()
    now = clock.now()
    conv = {
        "id": new_id,
        "tenant_id": tenant_id,
        "customer_id": customer["customer_id"],
        "channel": "web",
        "status": "open",
        "last_message_at": None,
        "created_at": now,
    }
    _DEMO_CONVERSATIONS[str(new_id)] = conv
    _DEMO_MESSAGES[str(new_id)] = []
    return _conv_out(conv)


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> list[ConversationOut]:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            repo = ConversationRepository(session, tenant_id)
            rows = await repo.list_for_customer(customer["customer_id"], limit=limit, offset=offset)
            return [_conv_out(r) for r in rows]
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    rows = [
        c for c in _DEMO_CONVERSATIONS.values()
        if str(c.get("customer_id")) == str(customer["customer_id"])
    ]
    rows.sort(
        key=lambda r: _fmt_dt(r.get("last_message_at") or r.get("created_at")) or "",
        reverse=True,
    )
    return [_conv_out(r) for r in rows[offset:offset + limit]]


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: uuid.UUID,
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
) -> ConversationOut:
    from app.db.session import is_real_session_down, mark_db_down

    conv = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            repo = ConversationRepository(session, tenant_id)
            conv = await repo.get_by_id(conversation_id, customer["customer_id"])
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        candidate = _DEMO_CONVERSATIONS.get(str(conversation_id))
        if candidate and str(candidate.get("customer_id")) == str(customer["customer_id"]):
            conv = candidate

    if not conv:
        raise NotFoundError("Conversation not found")
    return _conv_out(conv)


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID,
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
) -> Response:
    from app.db.session import is_real_session_down, mark_db_down

    deleted = False
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            repo = ConversationRepository(session, tenant_id)
            deleted = await repo.delete(conversation_id, customer["customer_id"])
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        candidate = _DEMO_CONVERSATIONS.get(str(conversation_id))
        if candidate and str(candidate.get("customer_id")) == str(customer["customer_id"]):
            _DEMO_CONVERSATIONS.pop(str(conversation_id), None)
            _DEMO_MESSAGES.pop(str(conversation_id), None)
            deleted = True

    if not deleted:
        raise NotFoundError("Conversation not found")
    return Response(status_code=204)


@router.post("/{conversation_id}/messages", status_code=202, response_model=SendMessageResponse)
async def send_message(
    conversation_id: uuid.UUID,
    body: MessageIn,
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
) -> SendMessageResponse:
    from app.api.auth import get_demo_customer_email
    from app.db.session import is_real_session_down, mark_db_down

    conv = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            conv_repo = ConversationRepository(session, tenant_id)
            conv = await conv_repo.get_by_id(conversation_id, customer["customer_id"])
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        candidate = _DEMO_CONVERSATIONS.get(str(conversation_id))
        if candidate and str(candidate.get("customer_id")) == str(customer["customer_id"]):
            conv = candidate

    if not conv:
        raise NotFoundError("Conversation not found")

    content_redacted = mask_pii(body.content)
    msg_id = uuid.uuid4()
    customer_email = ""

    if not db_failed:
        try:
            msg_repo = MessageRepository(session, tenant_id)
            msg = await msg_repo.create(
                conversation_id=conversation_id,
                customer_id=customer["customer_id"],
                role="customer",
                content=body.content,
                content_redacted=content_redacted,
            )
            msg_id = msg["id"]
            conv_repo = ConversationRepository(session, tenant_id)
            await conv_repo.update_last_message(conversation_id, clock.now())
            cust_repo = CustomerRepository(session, tenant_id)
            cust_row = await cust_repo.get_by_id(customer["customer_id"])
            if cust_row:
                customer_email = cust_row.get("email", "")
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        now = clock.now()
        demo_msg = {
            "id": msg_id,
            "conversation_id": conversation_id,
            "seq": len(_DEMO_MESSAGES.get(str(conversation_id), [])) + 1,
            "role": "customer",
            "content": body.content,
            "content_redacted": content_redacted,
            "created_at": now,
        }
        _DEMO_MESSAGES.setdefault(str(conversation_id), []).append(demo_msg)
        if str(conversation_id) in _DEMO_CONVERSATIONS:
            _DEMO_CONVERSATIONS[str(conversation_id)]["last_message_at"] = now
        customer_email = get_demo_customer_email(customer["customer_id"])

    asyncio.create_task(
        _run_graph_stub(
            str(conversation_id),
            str(customer["customer_id"]),
            body.content,
            tenant_id=str(tenant_id),
            customer_email=customer_email,
            message_id=str(msg_id),
        )
    )

    return SendMessageResponse(
        message_id=str(msg_id),
        stream_url=f"/conversations/{conversation_id}/stream",
    )


@router.get("/{conversation_id}/stream")
async def stream_conversation(
    conversation_id: uuid.UUID,
    customer: CurrentCustomer,
    session: DbSession,
    tenant_id: TenantId,
) -> StreamingResponse:
    from app.db.session import is_real_session_down, mark_db_down

    conv = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            conv_repo = ConversationRepository(session, tenant_id)
            conv = await conv_repo.get_by_id(conversation_id, customer["customer_id"])
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        candidate = _DEMO_CONVERSATIONS.get(str(conversation_id))
        if candidate and str(candidate.get("customer_id")) == str(customer["customer_id"]):
            conv = candidate

    if not conv:
        raise NotFoundError("Conversation not found")

    async def _generate() -> AsyncGenerator[str, None]:
        # Flush SSE response headers immediately so clients/proxies don't wait on first token
        yield ": connected\n\n"
        async for event in event_bus.subscribe(str(conversation_id)):
            yield format_sse(event)

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: uuid.UUID,
    session: DbSession,
    customer: CurrentCustomer,
    tenant_id: TenantId,
    limit: int = Query(50, ge=1, le=200),
    before_seq: Optional[int] = Query(None, ge=1),
) -> list[MessageOut]:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            conv_repo = ConversationRepository(session, tenant_id)
            conv = await conv_repo.get_by_id(conversation_id, customer["customer_id"])
            if not conv:
                raise NotFoundError("Conversation not found")

            msg_repo = MessageRepository(session, tenant_id)
            rows = await msg_repo.list_for_conversation(
                conversation_id=conversation_id,
                customer_id=customer["customer_id"],
                limit=limit,
                before_seq=before_seq,
            )
            return [_msg_out(r) for r in rows]
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    candidate = _DEMO_CONVERSATIONS.get(str(conversation_id))
    if candidate and str(candidate.get("customer_id")) != str(customer["customer_id"]):
        raise NotFoundError("Conversation not found")
    msgs = _DEMO_MESSAGES.get(str(conversation_id), [])
    return [_msg_out(m) for m in msgs]


# ---------------------------------------------------------------------------
# Real graph runner (P4+)
# ---------------------------------------------------------------------------

async def _run_graph_stub(
    conversation_id: str,
    customer_id: str,
    content: str,
    *,
    tenant_id: str,
    customer_email: str,
    message_id: Optional[str] = None,
) -> None:
    """
    Runs the real agent graph, persists the assistant reply, and streams via SSE.
    Uses DemoLLMClient / FakeEmbeddingClient when no external key or model is configured.
    """
    import uuid as _uuid
    from app.agents.state import AgentState
    from app.agents.graph import run_graph
    from app.core.llm import get_llm_client
    from app.core.embeddings import get_embedding_client
    from app.integrations.business_client import business_client as _biz_client
    from app.db.session import async_session_factory

    state = AgentState(
        tenant_id=_uuid.UUID(tenant_id),
        customer_id=_uuid.UUID(customer_id),
        conversation_id=_uuid.UUID(conversation_id),
        message_id=_uuid.UUID(message_id) if message_id else _uuid.uuid4(),
        raw_content=content,
        redacted_content=content,
    )

    async with async_session_factory() as session:
        try:
            result = await run_graph(
                state=state,
                llm=get_llm_client(),
                session=session,
                tenant_id=_uuid.UUID(tenant_id),
                embedding_client=get_embedding_client(),
                business_client=_biz_client,
                customer_email=customer_email,
            )
        except Exception:
            import logging as _logging
            _logging.getLogger("chat").exception("Graph error for conv %s", conversation_id)
            result = state
            result.final_reply = "I'm sorry, something went wrong. Please try again or contact support."

        sources = [
            {
                "doc_id": str(c.document_id),
                "title": c.document_title,
                "excerpt": c.passage[:200],
            }
            for c in (result.retrieved_chunks or [])
        ]
        esc_payload = (
            {"reason": result.escalate_reason or "Escalated to support"}
            if result.plan == "escalate"
            else None
        )

        # Persist assistant reply so history survives reload/refetch
        persisted_in_db = False
        from app.db.session import is_real_session_down, mark_db_down
        if not is_real_session_down(session):
            try:
                msg_repo = MessageRepository(session, _uuid.UUID(tenant_id))
                await msg_repo.create(
                    conversation_id=_uuid.UUID(conversation_id),
                    customer_id=_uuid.UUID(customer_id),
                    role="assistant",
                    content=result.final_reply,
                    content_redacted=result.final_reply,
                )
                conv_repo = ConversationRepository(session, _uuid.UUID(tenant_id))
                await conv_repo.update_last_message(_uuid.UUID(conversation_id), clock.now())
                if result.plan == "escalate":
                    await conv_repo.set_status(_uuid.UUID(conversation_id), "escalated")
                persisted_in_db = True
            except Exception:
                mark_db_down(session)

        if not persisted_in_db and settings.DEMO_MODE:
            now = clock.now()
            _DEMO_MESSAGES.setdefault(conversation_id, []).append({
                "id": _uuid.uuid4(),
                "conversation_id": _uuid.UUID(conversation_id),
                "seq": len(_DEMO_MESSAGES.get(conversation_id, [])) + 1,
                "role": "assistant",
                "content": result.final_reply,
                "content_redacted": result.final_reply,
                "created_at": now,
                "sources": sources,
                "escalation": esc_payload,
            })
            if conversation_id in _DEMO_CONVERSATIONS:
                _DEMO_CONVERSATIONS[conversation_id]["last_message_at"] = now
                if result.plan == "escalate":
                    _DEMO_CONVERSATIONS[conversation_id]["status"] = "escalated"

    await event_bus.publish(conversation_id, {
        "type": "message",
        "role": "assistant",
        "content": result.final_reply,
        "sources": sources,
        **({"escalation": esc_payload} if esc_payload else {}),
    })
    await event_bus.publish(conversation_id, {"type": "done"})

