from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import Integer, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_tenant_db, require_roles
from app.api.schemas import (
    AgentReplyIn,
    DocumentOut,
    GapDraftIn,
    GapPublishIn,
    OutboundOut,
    SimulateIn,
    TicketOut,
    TicketUpdateIn,
)
from app.core.config import get_settings
from app.models import (
    Company,
    Conversation,
    Document,
    DocumentStatus,
    Message,
    OutboundMessage,
    Ticket,
    User,
)
from app.services import assist
from app.services.channels import channel_status, deliver, handle_inbound
from app.services.ingestion import process_document
from app.services.language import language_label
from app.services.topics import TOPICS, topic_label

router = APIRouter(prefix="/admin", tags=["admin"])
staff = require_roles("admin", "agent")


@router.get("/stats")
async def stats(
    user: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> dict:
    cid = user.company_id  # explicit filters on aggregates, in addition to session scoping
    a = Message.role == "assistant"
    m = (
        await db.execute(
            select(
                func.count().filter(a).label("answers"),
                func.count().filter(a, Message.answered.is_(False)).label("unanswered"),
                func.count().filter(a, Message.escalated.is_(True)).label("escalated_msgs"),
                func.count().filter(Message.feedback_rating == 1).label("thumbs_up"),
                func.count().filter(Message.feedback_rating == -1).label("thumbs_down"),
                func.coalesce(func.sum(Message.input_tokens), 0).label("input_tokens"),
                func.coalesce(func.sum(Message.output_tokens), 0).label("output_tokens"),
                func.coalesce(func.sum(Message.cost_usd), 0).label("cost_usd"),
                func.avg(Message.latency_ms).filter(a).label("avg_latency_ms"),
                func.avg(Message.retrieval_score).filter(a).label("avg_retrieval_score"),
            )
            .select_from(Message)
            .where(Message.company_id == cid)
        )
    ).one()
    c = (
        await db.execute(
            select(
                func.count().label("conversations"),
                func.sum(case((Conversation.status == "escalated", 1), else_=0)).label("escalated"),
            )
            .select_from(Conversation)
            .where(Conversation.company_id == cid)
        )
    ).one()
    reasons = (
        await db.execute(
            select(Conversation.escalation_reason, func.count())
            .where(Conversation.company_id == cid, Conversation.escalation_reason.is_not(None))
            .group_by(Conversation.escalation_reason)
        )
    ).all()
    docs = (
        await db.execute(
            select(Document.status, func.count())
            .where(Document.company_id == cid)
            .group_by(Document.status)
        )
    ).all()
    daily = (
        await db.execute(
            select(
                func.date_trunc("day", Message.created_at).label("day"),
                func.count().label("answers"),
                func.sum(case((Message.answered.is_(False), 1), else_=0))
                .cast(Integer)
                .label("failed"),
                func.coalesce(func.sum(Message.cost_usd), 0).label("cost_usd"),
            )
            .where(a, Message.company_id == cid)
            .group_by("day")
            .order_by("day")
            .limit(60)
        )
    ).all()
    answers = m.answers or 0
    return {
        "conversations": c.conversations or 0,
        "escalated_conversations": int(c.escalated or 0),
        "escalation_reasons": {r: n for r, n in reasons},
        "answers": answers,
        "unanswered": m.unanswered,
        "answer_rate": round(1 - (m.unanswered / answers), 3) if answers else None,
        "feedback": {"up": m.thumbs_up, "down": m.thumbs_down},
        "tokens": {"input": int(m.input_tokens), "output": int(m.output_tokens)},
        "cost_usd": str(m.cost_usd),
        "avg_latency_ms": round(float(m.avg_latency_ms), 1) if m.avg_latency_ms else None,
        "avg_retrieval_score": round(float(m.avg_retrieval_score), 3)
        if m.avg_retrieval_score is not None
        else None,
        "documents": {s: n for s, n in docs},
        "csat": await _csat(db, cid),
        "channels": await _channels(db, cid),
        "daily": [
            {
                "day": d.day.date().isoformat(),
                "answers": d.answers,
                "failed": d.failed,
                "cost_usd": str(d.cost_usd),
            }
            for d in daily
        ],
    }


@router.get("/failed-answers")
async def failed_answers(
    limit: int = 50, _: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> list[dict]:
    """Assistant answers that were "I don't know", escalated, or thumbs-down."""
    rows = (
        (
            await db.execute(
                select(Message)
                .where(
                    Message.role == "assistant",
                    (Message.answered.is_(False))
                    | (Message.feedback_rating == -1)
                    | (Message.escalated.is_(True)),
                )
                .order_by(Message.created_at.desc())
                .limit(min(limit, 200))
            )
        )
        .scalars()
        .all()
    )
    out = []
    for msg in rows:
        question = (
            await db.execute(
                select(Message.content)
                .where(
                    Message.conversation_id == msg.conversation_id,
                    Message.role == "user",
                    Message.created_at <= msg.created_at,
                )
                .order_by(Message.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        out.append(
            {
                "message_id": str(msg.id),
                "conversation_id": str(msg.conversation_id),
                "question": question,
                "answer": msg.content,
                "answered": msg.answered,
                "escalated": msg.escalated,
                "feedback_rating": msg.feedback_rating,
                "feedback_comment": msg.feedback_comment,
                "retrieval_score": msg.retrieval_score,
                "created_at": msg.created_at.isoformat(),
            }
        )
    return out


@router.get("/tickets", response_model=list[TicketOut])
async def list_tickets(
    status_filter: str | None = None,
    _: CurrentUser = Depends(staff),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[Ticket]:
    stmt = select(Ticket).order_by(Ticket.created_at.desc()).limit(200)
    if status_filter:
        stmt = stmt.where(Ticket.status == status_filter)
    return list((await db.execute(stmt)).scalars())


@router.post("/conversations/{conversation_id}/resolve")
async def resolve_conversation(
    conversation_id: str,
    _: CurrentUser = Depends(staff),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict:
    conv = (
        await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    conv.status, conv.failure_count = "open", 0
    await db.commit()
    return {"status": "open"}


@router.post("/conversations/{conversation_id}/reply", status_code=201)
async def agent_reply(
    conversation_id: str,
    body: AgentReplyIn,
    user: CurrentUser = Depends(staff),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict:
    """A human agent answers in the customer's conversation (stored with role=agent)."""
    conv = (
        await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    msg = Message(
        company_id=user.company_id, conversation_id=conv.id, role="agent", content=body.message
    )
    db.add(msg)
    conv.updated_at = func.now()
    delivery = None
    if conv.channel in ("email", "whatsapp"):
        customer = await db.get(User, conv.user_id)
        to = customer.phone if conv.channel == "whatsapp" else customer.email
        if to:
            out = await deliver(
                db, user.company_id, conv.id, conv.channel, to, body.message,
                subject=f"Re: {conv.title}"[:300] if conv.channel == "email" else None,
            )  # fmt: skip
            delivery = out.status
    await db.commit()
    return {"id": str(msg.id), "delivery": delivery}


@router.patch("/tickets/{ticket_id}", response_model=TicketOut)
async def update_ticket(
    ticket_id: str,
    body: TicketUpdateIn,
    _: CurrentUser = Depends(staff),
    db: AsyncSession = Depends(get_tenant_db),
) -> Ticket:
    ticket = (await db.execute(select(Ticket).where(Ticket.id == ticket_id))).scalar_one_or_none()
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ticket not found")
    ticket.status = body.status
    await db.commit()
    return ticket


async def _csat(db: AsyncSession, cid) -> dict:
    rows = (
        await db.execute(
            select(Conversation.csat_score, func.count())
            .where(Conversation.company_id == cid, Conversation.csat_score.is_not(None))
            .group_by(Conversation.csat_score)
        )
    ).all()
    dist = {str(i): 0 for i in range(1, 6)}
    for score, n in rows:
        dist[str(score)] = n
    count = sum(dist.values())
    avg = sum(int(k) * v for k, v in dist.items()) / count if count else None
    return {"average": round(avg, 2) if avg else None, "count": count, "distribution": dist}


async def _channels(db: AsyncSession, cid) -> dict:
    rows = (
        await db.execute(
            select(Conversation.channel, func.count())
            .where(Conversation.company_id == cid)
            .group_by(Conversation.channel)
        )
    ).all()
    out = {"web": 0, "widget": 0, "email": 0, "whatsapp": 0}
    out.update({c: n for c, n in rows})
    return out


# ------------------------------------------------------------------ topics
@router.get("/topics")
async def topics(
    user: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> dict:
    cid = user.company_id
    a = (Message.role == "assistant") & (Message.company_id == cid) & Message.topic.is_not(None)
    per_topic = (
        await db.execute(
            select(
                Message.topic,
                func.count(),
                func.avg(case((Message.answered.is_(True), 1.0), else_=0.0)),
                func.avg(case((Message.escalated.is_(True), 1.0), else_=0.0)),
                func.avg(Conversation.csat_score),
            )
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(a)
            .group_by(Message.topic)
        )
    ).all()
    daily_rows = (
        await db.execute(
            select(
                func.date_trunc("day", Message.created_at).label("day"), Message.topic, func.count()
            )
            .where(a)
            .group_by("day", Message.topic)
            .order_by("day")
        )
    ).all()
    langs = (
        await db.execute(
            select(Message.language, func.count())
            .where(Message.company_id == cid, Message.role == "user", Message.language.is_not(None))
            .group_by(Message.language)
            .order_by(func.count().desc())
        )
    ).all()
    daily: dict[str, dict] = {}
    for day, topic, n in daily_rows:
        key = day.date().isoformat()
        daily.setdefault(key, {"day": key})[topic] = n
    rnd = lambda v: round(float(v), 3) if v is not None else None  # noqa: E731
    return {
        "topics": sorted(
            (
                {
                    "topic": t,
                    "label": topic_label(t),
                    "count": n,
                    "answer_rate": rnd(ans),
                    "escalation_rate": rnd(esc),
                    "csat": rnd(csat),
                }
                for t, n, ans, esc, csat in per_topic
            ),
            key=lambda r: r["count"],
            reverse=True,
        ),
        "daily": list(daily.values()),
        "languages": [
            {"language": lang, "label": language_label(lang), "count": n} for lang, n in langs
        ],
        "topic_keys": list(TOPICS) + ["other"],
    }


# ------------------------------------------------------------------ agent drafts
@router.post("/conversations/{conversation_id}/draft")
async def draft_reply(
    conversation_id: str, _: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> dict:
    conv = (
        await db.execute(select(Conversation).where(Conversation.id == conversation_id))
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    draft, citations = await assist.draft_agent_reply(db, conv)
    return {"draft": draft, "citations": citations}


# ------------------------------------------------------------------ knowledge gaps
@router.get("/knowledge-gaps")
async def knowledge_gaps(
    user: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> list[dict]:
    clusters = await assist.knowledge_gaps(db, user.company_id)
    return [
        {
            "id": c.id,
            "count": len(c.questions),
            "sample": c.questions[0].text,
            "last_asked": max(q.created_at for q in c.questions).isoformat(),
            "questions": [
                {
                    "text": q.text,
                    "conversation_id": str(q.conversation_id),
                    "created_at": q.created_at.isoformat(),
                }
                for q in c.questions[:30]
            ],
        }
        for c in clusters
    ]


@router.post("/knowledge-gaps/draft")
async def draft_gap(
    body: GapDraftIn, user: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> dict:
    company = await db.get(Company, user.company_id)
    title, content = await assist.draft_gap_article(
        company.name if company else "our store", body.questions
    )
    return {"title": title, "content": content}


@router.post("/knowledge-gaps/publish", response_model=DocumentOut, status_code=201)
async def publish_gap(
    body: GapPublishIn,
    background: BackgroundTasks,
    user: CurrentUser = Depends(require_roles("admin")),
    db: AsyncSession = Depends(get_tenant_db),
) -> Document:
    if "[[ADMIN:" in body.content:
        raise HTTPException(
            422, "Fill in every [[ADMIN: ...]] placeholder first"
        )
    slug = "-".join(
        w for w in "".join(c if c.isalnum() else " " for c in body.title.lower()).split()
    )[:60]
    data = body.content.encode()
    doc = Document(
        company_id=user.company_id,
        filename=f"faq-{slug or 'article'}.md",
        content_type="text/markdown",
        size_bytes=len(data),
        status=DocumentStatus.pending,
        uploaded_by=user.id,
        raw=data,
    )
    db.add(doc)
    questions = body.questions or [
        line[2:] for line in body.content.splitlines() if line.startswith("- ")
    ]
    await assist.resolve_gap_questions(db, user.company_id, questions)
    await db.commit()
    if get_settings().ingestion_mode == "sync":
        background.add_task(process_document, doc.id)
    else:
        from app.worker.queue import enqueue_document

        enqueue_document(doc.id)
    return doc


# ------------------------------------------------------------------ channels
@router.get("/channels")
async def channels(
    user: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> dict:
    company = await db.get(Company, user.company_id)
    base = get_settings().public_base_url.rstrip("/")
    q = f"token={company.inbound_token}"
    return {
        "email_webhook": f"{base}/channels/{company.slug}/email?{q}",
        "whatsapp_webhook": f"{base}/channels/{company.slug}/whatsapp?{q}",
        **channel_status(),
    }


@router.post("/channels/simulate")
async def simulate(
    body: SimulateIn, user: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> dict:
    """Pretend a customer messaged us on email/WhatsApp (demo without provider accounts)."""
    company = await db.get(Company, user.company_id)
    result = await handle_inbound(db, company, body.channel, body.sender, body.text, body.subject)
    await deliver(
        db, company.id, result["conversation_id"], body.channel, result.get("to") or body.sender,
        result["reply"], subject=f"Re: {body.subject or 'Your message'}" if body.channel == "email" else None,
    )  # fmt: skip
    await db.commit()
    return {"conversation_id": result["conversation_id"], "reply": result["reply"]}


@router.get("/outbox", response_model=list[OutboundOut])
async def outbox(
    _: CurrentUser = Depends(staff), db: AsyncSession = Depends(get_tenant_db)
) -> list[OutboundMessage]:
    rows = await db.execute(
        select(OutboundMessage).order_by(OutboundMessage.created_at.desc()).limit(100)
    )
    return list(rows.scalars())
