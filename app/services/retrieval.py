"""Hybrid retrieval: pgvector cosine search + Postgres full-text search, fused with
Reciprocal Rank Fusion, then re-ranked. Always scoped to one company."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Chunk, Document, DocumentStatus
from app.services.embeddings import get_embedder
from app.services.rerank import Reranker, get_reranker
from app.services.text import content_words

RRF_K = 60


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page: int | None
    content: str
    similarity: float  # cosine similarity to the query, used for escalation thresholds
    score: float = 0.0  # final ranking score (fused / re-ranked)


def _tsquery(question: str) -> str | None:
    words = sorted(content_words(question))
    return " | ".join(words) if words else None


async def retrieve(
    session: AsyncSession,
    company_id: uuid.UUID,
    question: str,
    *,
    top_k: int | None = None,
    hybrid: bool | None = None,
    reranker: Reranker | None = None,
) -> list[RetrievedChunk]:
    s = get_settings()
    top_k = top_k or s.retrieval_top_k
    hybrid = s.hybrid_search if hybrid is None else hybrid
    reranker = reranker or get_reranker()
    n = s.retrieval_candidates

    qvec = await get_embedder().embed_query(question)
    distance = Chunk.embedding.cosine_distance(qvec)
    base = (
        select(
            Chunk.id,
            Chunk.document_id,
            Document.filename,
            Chunk.page,
            Chunk.content,
            (literal(1.0) - distance).label("similarity"),
        )
        .join(Document, Document.id == Chunk.document_id)
        # Explicit tenant filter in addition to the session-level criteria.
        .where(Chunk.company_id == company_id, Document.status == DocumentStatus.ready)
    )

    vector_rows = (await session.execute(base.order_by(distance).limit(n))).all()
    ranked_lists = [vector_rows]

    tsq = _tsquery(question) if hybrid else None
    if tsq:
        query = func.to_tsquery("english", tsq)
        kw_stmt = (
            base.where(Chunk.tsv.op("@@")(query))
            .order_by(func.ts_rank_cd(Chunk.tsv, query).desc())
            .limit(n)
        )
        ranked_lists.append((await session.execute(kw_stmt)).all())

    fused: dict[uuid.UUID, RetrievedChunk] = {}
    for rows in ranked_lists:
        for rank, r in enumerate(rows):
            item = fused.get(r.id)
            if item is None:
                item = RetrievedChunk(
                    chunk_id=r.id,
                    document_id=r.document_id,
                    filename=r.filename,
                    page=r.page,
                    content=r.content,
                    similarity=float(r.similarity),
                )
                fused[r.id] = item
            item.score += 1.0 / (RRF_K + rank + 1)

    candidates = sorted(fused.values(), key=lambda c: c.score, reverse=True)[:n]
    if not candidates:
        return []

    # Normalise fused scores to [0,1] as the prior for the reranker.
    top = candidates[0].score
    priors = [c.score / top for c in candidates]
    scores = await reranker.score(question, [c.content for c in candidates], priors)
    for c, sc in zip(candidates, scores, strict=True):
        c.score = sc
    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[:top_k]


async def ensure_vector_extension(session: AsyncSession) -> None:
    await session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
