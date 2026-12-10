"""
Knowledge-base API - SPEC.md sections 8.6, 12.
Document upload, listing, status; chunk listing for staff/admin.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, File, Query, UploadFile
from pydantic import BaseModel

from app.config import settings
from app.core import clock
from app.db.repositories.kb import KBRepository
from app.deps import CurrentStaff, DbSession, TenantId
from app.errors import NotFoundError, ResolveAIError

router = APIRouter(prefix="/kb", tags=["knowledge-base"])

# In-memory demo KB store (populated lazily from SEED_DOCUMENTS when DB is unavailable)
_DEMO_KB_DOCS: list[dict[str, Any]] = []
_DEMO_KB_CHUNKS: list[dict[str, Any]] = []


def _ensure_demo_kb_seeded() -> None:
    if _DEMO_KB_DOCS:
        return
    from app.rag.ingest.chunker import chunk_text
    from app.rag.ingest.parsers import parse_document
    from app.rag.ingest.seed_docs import SEED_DOCUMENTS

    now_str = clock.now().isoformat()
    for doc in SEED_DOCUMENTS:
        doc_id = uuid.uuid5(uuid.NAMESPACE_DNS, f"demo-kb-{doc['filename']}")
        _DEMO_KB_DOCS.append({
            "id": doc_id,
            "title": doc["title"],
            "doc_type": doc["doc_type"],
            "status": "ready",
            "created_at": now_str,
            "processed_at": now_str,
        })
        parsed = parse_document(doc["content"].encode("utf-8"), doc["filename"])
        for ch in chunk_text(parsed, doc_metadata={"source": doc["filename"]}):
            _DEMO_KB_CHUNKS.append({
                "chunk_id": uuid.uuid4(),
                "document_id": doc_id,
                "document_title": doc["title"],
                "chunk_index": ch.index,
                "content": ch.text,
                "metadata": ch.metadata,
            })


def get_demo_kb_chunks() -> list[dict[str, Any]]:
    _ensure_demo_kb_seeded()
    return _DEMO_KB_CHUNKS


class DocumentOut(BaseModel):
    id: str
    title: str
    doc_type: str
    status: str
    created_at: str
    processed_at: Optional[str]


@router.get("/documents", response_model=list[DocumentOut])
async def list_documents(
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[DocumentOut]:
    from app.db.session import is_real_session_down, mark_db_down

    if not is_real_session_down(session):
        try:
            repo = KBRepository(session, tenant_id)
            rows = await repo.list_documents(limit=limit, offset=offset)
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise
            _ensure_demo_kb_seeded()
            rows = _DEMO_KB_DOCS[offset:offset + limit]
    else:
        _ensure_demo_kb_seeded()
        rows = _DEMO_KB_DOCS[offset:offset + limit]

    return [
        DocumentOut(
            id=str(r["id"]),
            title=r["title"],
            doc_type=r["doc_type"],
            status=r["status"],
            created_at=str(r["created_at"]),
            processed_at=str(r["processed_at"]) if r.get("processed_at") else None,
        )
        for r in rows
    ]


@router.get("/documents/{doc_id}", response_model=DocumentOut)
async def get_document(
    doc_id: uuid.UUID,
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
) -> DocumentOut:
    from app.db.session import is_real_session_down, mark_db_down

    doc = None
    db_failed = is_real_session_down(session)
    if not db_failed:
        try:
            repo = KBRepository(session, tenant_id)
            doc = await repo.get_document(doc_id)
        except ResolveAIError:
            raise
        except Exception:
            db_failed = True
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    if db_failed and settings.DEMO_MODE:
        _ensure_demo_kb_seeded()
        doc = next((d for d in _DEMO_KB_DOCS if str(d["id"]) == str(doc_id)), None)

    if not doc:
        raise NotFoundError("Document not found")
    return DocumentOut(
        id=str(doc["id"]),
        title=doc["title"],
        doc_type=doc["doc_type"],
        status=doc["status"],
        created_at=str(doc["created_at"]),
        processed_at=str(doc["processed_at"]) if doc.get("processed_at") else None,
    )


@router.post("/documents", status_code=202)
async def upload_document(
    session: DbSession,
    staff: CurrentStaff,
    tenant_id: TenantId,
    title: Optional[str] = Query(None),
    doc_type: str = Query("unknown"),
    file: UploadFile = File(...),
) -> dict:
    """
    Accept a document upload and queue it for ingestion.
    Reads content, creates the document record, then fires the pipeline async.
    """
    import asyncio  # noqa: PLC0415
    from app.core.embeddings import get_embedding_client  # noqa: PLC0415
    from app.db.session import async_session_factory  # noqa: PLC0415
    from app.rag.ingest.chunker import chunk_text  # noqa: PLC0415
    from app.rag.ingest.parsers import parse_document  # noqa: PLC0415
    from app.rag.ingest.pipeline import IngestionPipeline  # noqa: PLC0415

    content = await file.read()
    filename = file.filename or "upload.txt"
    doc_title = (title or "").strip() or filename

    from app.db.session import is_real_session_down, mark_db_down  # noqa: PLC0415

    if not is_real_session_down(session):
        try:
            repo = KBRepository(session, tenant_id)
            doc = await repo.create_document(
                title=doc_title,
                source_path=filename,
                doc_type=doc_type,
            )

            async def _run() -> None:
                async with async_session_factory() as bg_session:
                    pipeline = IngestionPipeline(bg_session, tenant_id, get_embedding_client())
                    await pipeline.ingest(doc["id"], content, filename)

            asyncio.create_task(_run())

            return {
                "document_id": str(doc["id"]),
                "status": "pending",
                "message": "Document queued for ingestion",
            }
        except ResolveAIError:
            raise
        except Exception:
            mark_db_down(session)
            if not settings.DEMO_MODE:
                raise

    _ensure_demo_kb_seeded()
    doc_id = uuid.uuid4()
    now_str = clock.now().isoformat()
    parsed = parse_document(content, filename)
    chunks = chunk_text(parsed, doc_metadata={"source": filename}) if parsed.strip() else []
    _DEMO_KB_DOCS.insert(0, {
        "id": doc_id,
        "title": doc_title,
        "doc_type": doc_type,
        "status": "ready" if chunks else "error",
        "created_at": now_str,
        "processed_at": now_str,
    })
    for ch in chunks:
        _DEMO_KB_CHUNKS.append({
            "chunk_id": uuid.uuid4(),
            "document_id": doc_id,
            "document_title": doc_title,
            "chunk_index": ch.index,
            "content": ch.text,
            "metadata": ch.metadata,
        })
    return {
        "document_id": str(doc_id),
        "status": "ready" if chunks else "error",
        "message": f"Document indexed ({len(chunks)} chunks) in demo mode",
    }

