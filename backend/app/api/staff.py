"""
Staff API - SPEC.md sections 8.4, 11.
Escalation queue, claiming, resolving, posting staff replies.
"""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.core import clock
from app.db.repositories.conversations import ConversationRepository
from app.db.repositories.escalations import EscalationRepository
from app.db.repositories.messages import MessageRepository
from app.deps import CurrentStaff, DbSession, TenantId, require_role
from app.errors import ForbiddenError, NotFoundError

router = APIRouter(prefix="/staff", tags=["staff"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class EscalationOut(BaseModel):
    id: str
    customer_id: str
    issue_id: str
    reason: str
    status: str
    priority: str = "normal"
    customer_email: str = ""
    queued_at: str
    created_at: str
    handoff_package: dict = {}
    claimed_by: Optional[str] = None
    claimed_at: Optional[str] = None


class StaffReplyIn(BaseModel):
    content: str


CLAIM_MESSAGE = "✅ A support specialist has claimed your case and will follow up shortly."
RESOLVE_MESSAGE = "✅ Your case has been resolved. Thank you for your patience."


async def _notify_customer(
    session, tenant_id, conversation_id: uuid.UUID, customer_id: uuid.UUID, content: str
) -> None:
    """Post a staff message into the customer's conversation and update activity."""
    msg_repo = MessageRepository(session, tenant_id)
    conv_repo = ConversationRepository(session, tenant_id)
    msg = await msg_repo.create(
        conversation_id=conversation_id,
        customer_id=customer_id,
        role="staff",
        content=content,
        content_redacted=content,
    )
    await conv_repo.update_last_message(conversation_id, clock.now())
    await event_bus.publish(str(conversation_id), {
        "type": "message", "role": "staff", "content": content,
    })
    return msg


def _notify_customer_demo(conversation_id: str, content: str) -> None:
    """In-memory fallback: append a staff message to the demo store."""
    from app.api.chat import _DEMO_MESSAGES, _DEMO_CONVERSATIONS
    now = clock.now()
    _DEMO_MESSAGES.setdefault(conversation_id, []).append({
        "id": uuid.uuid4(),
        "conversation_id": uuid.UUID(conversation_id),
        "seq": len(_DEMO_MESSAGES.get(conversation_id, [])) + 1,
        "role": "staff",
        "content": content,
        "content_redacted": content,
        "created_at": now,
    })
    if conversation_id in _DEMO_CONVERSATIONS:
        _DEMO_CONVERSATIONS[conversation_id]["last_message_at"] = now


# ---------------------------------------------------------------------------
# Escalation queue
# ---------------------------------------------------------------------------

def _row_to_escalation_out(r: dict) -> EscalationOut:
    pkg = r.get("handoff_package") or {}
    if isinstance(pkg, str):
        try:
            import json
            pkg = json.loads(pkg)
        except Exception:
            pkg = {}
    priority = pkg.get("priority", "normal") if isinstance(pkg, dict) else "normal"
    email = r.get("customer_email") or (
        pkg.get("customer_email", "") if isinstance(pkg, dict) else ""
    )
    created_str = str(r["created_at"])
    return EscalationOut(
        id=str(r["id"]),
        customer_id=str(r["customer_id"]),
        issue_id=str(r["issue_id"]),
        reason=r.get("reason", ""),
        status=r.get("status", "queued"),
        priority=priority,
        customer_email=email or "",
        queued_at=created_str,
        created_at=created_str,
        handoff_package=pkg if isinstance(pkg, dict) else {},
        claimed_by=str(r["claimed_by"]) if r.get("claimed_by") else None,
        claimed_at=str(r["claimed_at"]) if r.get("claimed_at") else None,
    )


from app.config import settings
from app.core.sse import event_bus
from app.errors import ForbiddenError, NotFoundError, ResolveAIError
from app.handoff.queue import _DEMO_ESCALATIONS


@router.get("/escalations", response_model=list[EscalationOut])
async def list_escalations(
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
    status: Optional[str] = Query("queued"),
    limit: int = Query(50, ge=1, le=200),
) -> list[EscalationOut]:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            repo = EscalationRepository(session, tenant_id)
            if hasattr(repo, "list_escalations") and callable(getattr(repo, "list_escalations")):
                rows = await repo.list_escalations(status=status, limit=limit)
            else:
                rows = await repo.list_queued(limit=limit)
            return [_row_to_escalation_out(r) for r in rows]
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if status == "active":
        rows = [e for e in _DEMO_ESCALATIONS if e.get("status") in ("queued", "claimed")]
    elif status and status != "all":
        rows = [e for e in _DEMO_ESCALATIONS if e.get("status") == status]
    else:
        rows = list(_DEMO_ESCALATIONS)
    return [_row_to_escalation_out(r) for r in rows[:limit]]


@router.get("/escalations/{escalation_id}", response_model=EscalationOut)
async def get_escalation(
    escalation_id: uuid.UUID,
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
) -> EscalationOut:
    from app.db.session import is_real_session_down, mark_db_down

    esc = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            repo = EscalationRepository(session, tenant_id)
            esc = await repo.get_by_id(escalation_id)
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        esc = next((e for e in _DEMO_ESCALATIONS if str(e["id"]) == str(escalation_id)), None)

    if not esc:
        raise NotFoundError("Escalation not found")
    return _row_to_escalation_out(esc)


@router.get("/escalations/{escalation_id}/handoff")
async def get_escalation_handoff(
    escalation_id: uuid.UUID,
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
) -> dict:
    from app.db.session import is_real_session_down, mark_db_down

    esc = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            repo = EscalationRepository(session, tenant_id)
            esc = await repo.get_by_id(escalation_id)
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        esc = next((e for e in _DEMO_ESCALATIONS if str(e["id"]) == str(escalation_id)), None)

    if not esc:
        raise NotFoundError("Escalation not found")
    return esc.get("handoff_package") or {}


@router.post("/escalations/{escalation_id}/claim", response_model=EscalationOut)
async def claim_escalation(
    escalation_id: uuid.UUID,
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
) -> EscalationOut:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            repo = EscalationRepository(session, tenant_id)
            esc = await repo.get_by_id(escalation_id)
            if not esc:
                raise NotFoundError("Escalation not found")
            if esc["status"] != "queued":
                raise ForbiddenError("Escalation is not in queued state")

            await repo.claim(escalation_id, staff["staff_id"], clock.now())
            esc = await repo.get_by_id(escalation_id)
            conv_id_str = (esc.get("handoff_package") or {}).get("conversation_id") if esc else None
            if conv_id_str:
                try:
                    await _notify_customer(
                        session, tenant_id, uuid.UUID(str(conv_id_str)),
                        esc["customer_id"], CLAIM_MESSAGE,
                    )
                except ResolveAIError:
                    raise
                except Exception:
                    pass
            return _row_to_escalation_out(esc)
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    esc = next((e for e in _DEMO_ESCALATIONS if str(e["id"]) == str(escalation_id)), None)
    if not esc:
        raise NotFoundError("Escalation not found")
    if esc["status"] != "queued":
        raise ForbiddenError("Escalation is not in queued state")
    esc["status"] = "claimed"
    esc["claimed_by"] = str(staff["staff_id"])
    esc["claimed_at"] = clock.now().isoformat()
    conv_id_str = (esc.get("handoff_package") or {}).get("conversation_id")
    if conv_id_str:
        _notify_customer_demo(conv_id_str, CLAIM_MESSAGE)
    return _row_to_escalation_out(esc)


@router.post("/escalations/{escalation_id}/resolve")
async def resolve_escalation(
    escalation_id: uuid.UUID,
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
) -> dict:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            repo = EscalationRepository(session, tenant_id)
            esc = await repo.get_by_id(escalation_id)
            if not esc:
                raise NotFoundError("Escalation not found")

            await repo.resolve(escalation_id, clock.now())
            conv_id_str = (esc.get("handoff_package") or {}).get("conversation_id")
            if conv_id_str:
                try:
                    conv_uuid = uuid.UUID(str(conv_id_str))
                    await _notify_customer(
                        session, tenant_id, conv_uuid, esc["customer_id"], RESOLVE_MESSAGE
                    )
                    await ConversationRepository(session, tenant_id).set_status(conv_uuid, "closed")
                except ResolveAIError:
                    raise
                except Exception:
                    pass
            return {"ok": True, "escalation_id": str(escalation_id)}
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    esc = next((e for e in _DEMO_ESCALATIONS if str(e["id"]) == str(escalation_id)), None)
    if not esc:
        raise NotFoundError("Escalation not found")
    esc["status"] = "resolved"
    conv_id_str = (esc.get("handoff_package") or {}).get("conversation_id")
    if conv_id_str:
        _notify_customer_demo(conv_id_str, RESOLVE_MESSAGE)
    return {"ok": True, "escalation_id": str(escalation_id)}


# ---------------------------------------------------------------------------
# Staff reply to conversation
# ---------------------------------------------------------------------------

@router.post("/conversations/{conversation_id}/reply")
async def staff_reply(
    conversation_id: uuid.UUID,
    body: StaffReplyIn,
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
) -> dict:
    """
    Post a staff reply into a conversation and publish via SSE so connected
    customers receive the reply immediately.
    """
    from app.api.chat import _DEMO_CONVERSATIONS, _DEMO_MESSAGES
    from app.db.session import is_real_session_down, mark_db_down

    msg_id: uuid.UUID | None = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            conv_repo = ConversationRepository(session, tenant_id)
            conv = await conv_repo.get_by_id_staff(conversation_id)
            if not conv:
                raise NotFoundError("Conversation not found")

            msg_repo = MessageRepository(session, tenant_id)
            msg = await msg_repo.create(
                conversation_id=conversation_id,
                customer_id=conv["customer_id"],
                role="staff",
                content=body.content,
                content_redacted=body.content,
            )
            msg_id = msg["id"]
            await conv_repo.update_last_message(conversation_id, clock.now())
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        conv = _DEMO_CONVERSATIONS.get(str(conversation_id))
        if not conv:
            raise NotFoundError("Conversation not found")
        msg_id = uuid.uuid4()
        now = clock.now()
        _DEMO_MESSAGES.setdefault(str(conversation_id), []).append({
            "id": msg_id,
            "conversation_id": conversation_id,
            "seq": len(_DEMO_MESSAGES.get(str(conversation_id), [])) + 1,
            "role": "staff",
            "content": body.content,
            "content_redacted": body.content,
            "created_at": now,
        })
        conv["last_message_at"] = now

    await event_bus.publish(str(conversation_id), {
        "type": "message",
        "role": "staff",
        "content": body.content,
    })

    return {"message_id": str(msg_id), "ok": True}

