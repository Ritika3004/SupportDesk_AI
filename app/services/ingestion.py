"""Document ingestion: parse -> chunk -> embed -> store, with status tracking."""

import uuid

from sqlalchemy import delete, select, update

from app.core.config import get_settings
from app.core.db import system_session
from app.core.logging import get_logger
from app.models import Chunk, Document, DocumentStatus
from app.services.chunking import chunk_pages
from app.services.embeddings import get_embedder
from app.services.injection import sanitize_document_text
from app.services.parsing import detect_kind, parse_document

log = get_logger(__name__)
EMBED_BATCH = 64


async def process_document(document_id: uuid.UUID) -> None:
    s = get_settings()
    async with system_session() as session:
        doc = (
            await session.execute(
                select(Document).where(Document.id == document_id).with_for_update()
            )
        ).scalar_one_or_none()
        if doc is None:
            log.warning("ingest_missing_document", document_id=str(document_id))
            return
        company_id, filename = doc.company_id, doc.filename
        doc.status = DocumentStatus.processing
        doc.error = None
        await session.commit()

    log.info("ingest_start", document_id=str(document_id), company_id=str(company_id))
    try:
        async with system_session() as session:
            raw = (
                await session.execute(select(Document.raw).where(Document.id == document_id))
            ).scalar_one()
            content_type = (
                await session.execute(
                    select(Document.content_type).where(Document.id == document_id)
                )
            ).scalar_one()

        pages = parse_document(raw, detect_kind(filename, content_type))
        for p in pages:
            p.text = sanitize_document_text(p.text)
        drafts = chunk_pages(pages, s.chunk_tokens, s.chunk_overlap_tokens)
        if not drafts:
            raise ValueError("No extractable text found in document")

        embedder = get_embedder()
        vectors: list[list[float]] = []
        for i in range(0, len(drafts), EMBED_BATCH):
            batch = drafts[i : i + EMBED_BATCH]
            vectors.extend(await embedder.embed_documents([d.text for d in batch]))

        async with system_session() as session:
            # Idempotent re-processing: replace existing chunks.
            await session.execute(delete(Chunk).where(Chunk.document_id == document_id))
            session.add_all(
                Chunk(
                    company_id=company_id,
                    document_id=document_id,
                    chunk_index=d.index,
                    page=d.page,
                    content=d.text,
                    token_count=d.tokens,
                    embedding=v,
                )
                for d, v in zip(drafts, vectors, strict=True)
            )
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(status=DocumentStatus.ready, num_chunks=len(drafts), error=None)
            )
            await session.commit()
        log.info("ingest_done", document_id=str(document_id), chunks=len(drafts))
    except Exception as exc:
        log.exception("ingest_failed", document_id=str(document_id))
        async with system_session() as session:
            await session.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(status=DocumentStatus.failed, error=str(exc)[:1000])
            )
            await session.commit()
