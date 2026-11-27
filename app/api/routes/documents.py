import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user, get_tenant_db, require_roles
from app.api.schemas import DocumentOut, SearchIn
from app.core.config import get_settings
from app.models import Document, DocumentStatus
from app.services.ingestion import process_document
from app.services.parsing import UnsupportedFileError, detect_kind
from app.services.retrieval import retrieve

router = APIRouter(prefix="/documents", tags=["documents"])
staff = require_roles("admin", "agent")


@router.post("", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Document:
    s = get_settings()
    filename = file.filename or "upload"
    try:
        detect_kind(filename, file.content_type)
    except UnsupportedFileError as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc
    data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "File too large")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")

    doc = Document(
        company_id=user.company_id,
        filename=filename,
        content_type=file.content_type or "application/octet-stream",
        size_bytes=len(data),
        status=DocumentStatus.pending,
        uploaded_by=user.id,
        raw=data,
    )
    db.add(doc)
    await db.commit()

    if s.ingestion_mode == "sync":
        background.add_task(process_document, doc.id)
    else:
        from app.worker.queue import enqueue_document

        enqueue_document(doc.id)
    return doc


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    _: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> list[Document]:
    return list((await db.execute(select(Document).order_by(Document.created_at.desc()))).scalars())


async def _get_doc(db: AsyncSession, document_id: uuid.UUID) -> Document:
    doc = (
        await db.execute(select(Document).where(Document.id == document_id))
    ).scalar_one_or_none()
    if doc is None:  # other tenants' documents are invisible -> 404, not 403
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID,
    _: CurrentUser = Depends(staff),
    db: AsyncSession = Depends(get_tenant_db),
) -> Document:
    return await _get_doc(db, document_id)


@router.delete("/{document_id}", status_code=204)
async def delete_document(
    document_id: uuid.UUID,
    _: CurrentUser = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> None:
    await db.delete(await _get_doc(db, document_id))
    await db.commit()


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=202)
async def reprocess_document(
    document_id: uuid.UUID,
    background: BackgroundTasks,
    _: CurrentUser = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Document:
    doc = await _get_doc(db, document_id)
    doc.status = DocumentStatus.pending
    await db.commit()
    if get_settings().ingestion_mode == "sync":
        background.add_task(process_document, doc.id)
    else:
        from app.worker.queue import enqueue_document

        enqueue_document(doc.id)
    return doc


@router.post("/search")
async def search(
    body: SearchIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[dict]:
    chunks = await retrieve(db, user.company_id, body.query, top_k=body.top_k)
    return [
        {
            "document_id": str(c.document_id),
            "filename": c.filename,
            "page": c.page,
            "similarity": round(c.similarity, 4),
            "score": round(c.score, 4),
            "content": c.content,
        }
        for c in chunks
    ]
