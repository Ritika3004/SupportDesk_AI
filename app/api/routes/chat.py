import json
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, get_current_user, get_tenant_db, rate_limited_user
from app.api.schemas import (
    ChatIn,
    CloseIn,
    ConversationDetail,
    ConversationOut,
    FeedbackIn,
    MemoryOut,
    MessageOut,
    OrderOut,
    PendingActionOut,
)
from app.core.db import tenant_session
from app.models import (
    Attachment,
    Conversation,
    CustomerMemory,
    Message,
    Order,
    PendingAction,
    User,
)
from app.services.chat import Actor, ImageInput, decode_image, run_turn
from app.services.tools import confirm_action

router = APIRouter(tags=["chat"])


async def _load_conversation(
    db: AsyncSession,
    user: CurrentUser,
    conversation_id: uuid.UUID | None,
    *,
    create: bool,
    channel: str = "web",
) -> Conversation:
    if conversation_id is None:
        if not create:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
        conv = Conversation(company_id=user.company_id, user_id=user.id, channel=channel)
        db.add(conv)
        await db.flush()
        return conv
    stmt = select(Conversation).where(Conversation.id == conversation_id)
    if not user.is_staff:
        stmt = stmt.where(Conversation.user_id == user.id)
    conv = (await db.execute(stmt)).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


def _image(body: ChatIn) -> ImageInput | None:
    if body.image is None:
        return None
    try:
        return decode_image(body.image.media_type, body.image.data, body.image.filename)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


def _actor(user: CurrentUser) -> Actor:
    return Actor(user_id=user.id, company_id=user.company_id, role=user.role)


@router.post("/chat")
async def chat(
    body: ChatIn,
    user: CurrentUser = Depends(rate_limited_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict:
    """Non-streaming variant: returns the final answer with citations."""
    image = _image(body)
    conv = await _load_conversation(
        db, user, body.conversation_id, create=True, channel=body.channel
    )
    result: dict = {"conversation_id": str(conv.id), "pending_actions": [], "tools": []}
    async for event in run_turn(db, _actor(user), conv, body.message, image=image):
        if event["type"] == "done":
            result.update({k: v for k, v in event.items() if k != "type"})
        elif event["type"] == "pending_action":
            result["pending_actions"].append({k: v for k, v in event.items() if k != "type"})
        elif event["type"] == "tool":
            result["tools"].append(event["name"])
    return result


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"


@router.post("/chat/stream")
async def chat_stream(
    body: ChatIn, user: CurrentUser = Depends(rate_limited_user)
) -> StreamingResponse:
    """Server-Sent Events: meta, token*, tool*, pending_action*, escalated?, done."""
    # Validate access before the stream starts so errors are real HTTP status codes.
    image = _image(body)
    async with tenant_session(user.company_id) as db:
        conv = await _load_conversation(
            db, user, body.conversation_id, create=True, channel=body.channel
        )
        await db.commit()
        conversation_id = conv.id

    async def events() -> AsyncIterator[str]:
        async with tenant_session(user.company_id) as db:
            conv = await db.get(Conversation, conversation_id)
            try:
                async for event in run_turn(db, _actor(user), conv, body.message, image=image):
                    yield _sse(event)
            except Exception:  # noqa: BLE001 - never leave the client hanging
                yield _sse({"type": "error", "message": "internal error"})
                raise

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    status_filter: str | None = None,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[ConversationOut]:
    last_msg = (
        select(Message.content)
        .where(Message.conversation_id == Conversation.id)
        .order_by(Message.created_at.desc())
        .limit(1)
        .correlate(Conversation)
        .scalar_subquery()
    )
    stmt = (
        select(Conversation, User.email, last_msg)
        .join(User, User.id == Conversation.user_id)
        .order_by(Conversation.updated_at.desc())
        .limit(200)
    )
    if not user.is_staff:
        stmt = stmt.where(Conversation.user_id == user.id)
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)
    out = []
    for conv, email, last in (await db.execute(stmt)).all():
        item = ConversationOut.model_validate(conv)
        item.customer_email, item.last_message = email, (last or "")[:160]
        out.append(item)
    return out


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> ConversationDetail:
    stmt = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(selectinload(Conversation.messages))
    )
    if not user.is_staff:
        stmt = stmt.where(Conversation.user_id == user.id)
    conv = (await db.execute(stmt)).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    pending = (
        await db.execute(
            select(PendingAction).where(
                PendingAction.conversation_id == conv.id, PendingAction.status == "pending"
            )
        )
    ).scalars()
    email = (await db.execute(select(User.email).where(User.id == conv.user_id))).scalar()
    detail = ConversationDetail(
        **ConversationOut.model_validate(conv).model_dump(),
        messages=[MessageOut.model_validate(m) for m in conv.messages],
        pending_actions=[PendingActionOut.model_validate(a) for a in pending],
    )
    detail.customer_email = email
    return detail


@router.get("/orders", response_model=list[OrderOut])
async def list_orders(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_tenant_db)
) -> list[OrderOut]:
    """Customers see their own orders; staff see every order in the company."""
    stmt = (
        select(Order, User.email)
        .join(User, User.id == Order.customer_id)
        .order_by(Order.placed_at.desc())
        .limit(200)
    )
    if not user.is_staff:
        stmt = stmt.where(Order.customer_id == user.id)
    out = []
    for order, email in (await db.execute(stmt)).all():
        item = OrderOut.model_validate(order)
        item.customer_email = email
        out.append(item)
    return out


@router.post("/messages/{message_id}/feedback", status_code=204)
async def feedback(
    message_id: uuid.UUID,
    body: FeedbackIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> None:
    stmt = (
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == message_id, Message.role == "assistant")
    )
    if not user.is_staff:
        stmt = stmt.where(Conversation.user_id == user.id)
    msg = (await db.execute(stmt)).scalar_one_or_none()
    if msg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    msg.feedback_rating = body.rating
    msg.feedback_comment = body.comment
    await db.commit()


async def _get_action(db: AsyncSession, user: CurrentUser, action_id: uuid.UUID) -> PendingAction:
    action = (
        await db.execute(
            select(PendingAction).where(
                PendingAction.id == action_id, PendingAction.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if action is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action not found")
    return action


@router.post("/actions/{action_id}/confirm")
async def confirm(
    action_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict:
    action = await _get_action(db, user, action_id)
    try:
        result = await confirm_action(db, action, user.id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    db.add(
        Message(
            company_id=user.company_id,
            conversation_id=action.conversation_id,
            role="assistant",
            content=f"Done - your request was submitted (ticket {result['ticket_id'][:8]}).",
        )
    )
    await db.commit()
    return {"status": "confirmed", **result}


@router.post("/actions/{action_id}/cancel")
async def cancel(
    action_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict:
    action = await _get_action(db, user, action_id)
    if action.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Action is already {action.status}")
    action.status = "cancelled"
    await db.commit()
    return {"status": "cancelled"}


@router.get("/attachments/{attachment_id}")
async def get_attachment(
    attachment_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> Response:
    stmt = select(Attachment).where(Attachment.id == attachment_id)
    if not user.is_staff:
        stmt = stmt.where(Attachment.user_id == user.id)
    att = (await db.execute(stmt)).scalar_one_or_none()
    if att is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found")
    data = (await db.execute(select(Attachment.data).where(Attachment.id == att.id))).scalar_one()
    return Response(
        data,
        media_type=att.content_type,
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/conversations/{conversation_id}/close")
async def close_conversation(
    conversation_id: uuid.UUID,
    body: CloseIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> dict:
    """Customer ends the chat, optionally rating it 1-5 (CSAT)."""
    conv = await _load_conversation(db, user, conversation_id, create=False)
    conv.status = "closed"
    conv.closed_at = func.now()
    if body.score is not None:
        conv.csat_score = body.score
        conv.csat_comment = body.comment
    await db.commit()
    return {"status": "closed"}


@router.get("/me/memory", response_model=list[MemoryOut])
async def my_memory(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_tenant_db)
) -> list[CustomerMemory]:
    rows = (
        await db.execute(
            select(CustomerMemory)
            .where(CustomerMemory.user_id == user.id)
            .order_by(CustomerMemory.kind.desc(), CustomerMemory.created_at.desc())
        )
    ).scalars()
    return list(rows)


@router.delete("/me/memory/{memory_id}", status_code=204)
async def forget_one(
    memory_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_tenant_db),
) -> None:
    result = await db.execute(
        delete(CustomerMemory).where(
            CustomerMemory.id == memory_id, CustomerMemory.user_id == user.id
        )
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found")
    await db.commit()


@router.delete("/me/memory", status_code=204)
async def forget_all(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_tenant_db)
) -> None:
    await db.execute(delete(CustomerMemory).where(CustomerMemory.user_id == user.id))
    await db.commit()
