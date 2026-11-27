"""One customer turn: retrieve -> LLM (+tools loop) -> citations -> escalation -> persist.

Yields event dicts consumed by the SSE endpoint (or collected for the JSON endpoint).
"""

import base64
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import Attachment, Company, Conversation, Message, Ticket
from app.services import escalation as esc
from app.services.injection import detect_injection, sanitize_user_text
from app.services.language import detect_language, language_label
from app.services.llm import LLMError, ResilientLLM, StreamDone, TextDelta, Usage, get_llm
from app.services.llm.pricing import estimate_cost
from app.services.memory import memory_context, refresh_conversation_summary
from app.services.prompts import build_user_turn, extract_citations, is_idk, system_prompt
from app.services.retrieval import RetrievedChunk, retrieve
from app.services.tools import TOOL_SPECS, ToolContext, execute_tool
from app.services.topics import classify_topic

log = get_logger(__name__)
HISTORY_MESSAGES = 10
HANDOFF_TEXT = (
    "I've passed this conversation to a member of our support team - "
    "they'll follow up with you shortly."
)
ERROR_TEXT = "Sorry, I'm having trouble answering right now. A human agent will follow up."
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024


@dataclass
class Actor:
    user_id: uuid.UUID
    company_id: uuid.UUID
    role: str


@dataclass
class ImageInput:
    media_type: str
    data: bytes
    filename: str = "photo"


def decode_image(media_type: str, b64: str, filename: str | None = None) -> ImageInput:
    if media_type not in IMAGE_TYPES:
        raise ValueError("Unsupported image type")
    try:
        data = base64.b64decode(b64, validate=True)
    except ValueError as exc:
        raise ValueError("Image is not valid base64") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be between 1 byte and 5 MB")
    return ImageInput(media_type, data, (filename or "photo")[:200])


async def _history(session: AsyncSession, conversation_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        (
            await session.execute(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.role.in_(["user", "assistant"]),
                )
                .order_by(Message.created_at.desc())
                .limit(HISTORY_MESSAGES)
            )
        )
        .scalars()
        .all()
    )
    history = [
        {
            "role": m.role,
            # Past photos aren't re-sent (cost); the model just knows one was shared.
            "content": f"[customer attached a photo] {m.content}" if m.attachment_id else m.content,
        }
        for m in reversed(rows)
    ]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return history


async def _escalate(
    session: AsyncSession, actor: Actor, conv: Conversation, reason: str, question: str
) -> None:
    conv.status = "escalated"
    conv.escalation_reason = reason
    session.add(
        Ticket(
            company_id=actor.company_id,
            conversation_id=conv.id,
            user_id=actor.user_id,
            subject=f"Escalation: {reason.replace('_', ' ')}",
            description=f"Last customer message:\n{question}",
            priority="high"
            if reason in ("negative_sentiment", "customer_requested_human")
            else "normal",
            kind="escalation",
        )
    )


async def _retrieval_query(llm: ResilientLLM, question: str, language: str) -> str:
    """Docs are English: translate non-English questions into an English search query."""
    if language == "en" or llm.name == "fake":
        return question
    try:
        resp = await llm.complete(
            system=(
                "Translate the customer's message into a concise English search query for a "
                "help-center search. Keep order numbers. Output only the query."
            ),
            messages=[{"role": "user", "content": f"<message>{question}</message>"}],
            max_tokens=1024,
            effort="low",
        )
        return resp.text.strip()[:500] or question
    except LLMError as exc:
        log.warning("query_translation_failed", error=str(exc))
        return question


async def run_turn(
    session: AsyncSession,
    actor: Actor,
    conversation: Conversation,
    raw_question: str,
    *,
    image: ImageInput | None = None,
    llm: ResilientLLM | None = None,
) -> AsyncIterator[dict[str, Any]]:
    s = get_settings()
    llm = llm or get_llm()
    started = time.perf_counter()
    request_id = structlog.contextvars.get_contextvars().get("request_id")

    question = sanitize_user_text(raw_question)
    injection_hits = detect_injection(question)
    if injection_hits:
        log.warning(
            "prompt_injection_suspected",
            conversation_id=str(conversation.id),
            patterns=injection_hits[:3],
        )
    sentiment = esc.sentiment_score(question)
    asked_for_human = esc.wants_human(question)
    language = detect_language(question)
    conversation.language = language
    if conversation.status == "closed":
        conversation.status, conversation.closed_at = "open", None

    history = await _history(session, conversation.id)

    attachment_id: uuid.UUID | None = None
    if image is not None:
        att = Attachment(
            company_id=actor.company_id,
            conversation_id=conversation.id,
            user_id=actor.user_id,
            content_type=image.media_type,
            filename=image.filename,
            size_bytes=len(image.data),
            data=image.data,
        )
        session.add(att)
        await session.flush()
        attachment_id = att.id

    user_msg = Message(
        company_id=actor.company_id,
        conversation_id=conversation.id,
        role="user",
        content=question,
        sentiment=sentiment,
        request_id=request_id,
        language=language,
        attachment_id=attachment_id,
    )
    session.add(user_msg)
    if not conversation.title:
        conversation.title = question[:80]
    await session.flush()
    yield {
        "type": "meta",
        "conversation_id": str(conversation.id),
        "language": language,
        "language_label": language_label(language),
    }

    # Already with a human: don't let the bot keep talking over them.
    if conversation.status == "escalated":
        answer = "Your conversation is with our support team; an agent will reply here soon."
        msg = Message(
            company_id=actor.company_id,
            conversation_id=conversation.id,
            role="assistant",
            content=answer,
            escalated=True,
            request_id=request_id,
            language="en",
        )
        session.add(msg)
        await session.commit()
        yield {"type": "token", "text": answer}
        yield {
            "type": "done",
            "message_id": str(msg.id),
            "answer": answer,
            "answered": False,
            "escalated": True,
            "escalation_reason": conversation.escalation_reason,
            "citations": [],
            "language": language,
            "topic": None,
            "attachment_id": str(attachment_id) if attachment_id else None,
        }
        return

    company = await session.get(Company, actor.company_id)
    search_query = await _retrieval_query(llm, question, language)
    chunks: list[RetrievedChunk] = await retrieve(session, actor.company_id, search_query)
    top_similarity = max((c.similarity for c in chunks), default=0.0)
    memory = await memory_context(session, actor.user_id, conversation.id)

    turn_text = build_user_turn(question, chunks, bool(injection_hits), memory, language)
    user_content: str | list[dict[str, Any]] = turn_text
    if image is not None:
        user_content = [
            {
                "type": "image",
                "media_type": image.media_type,
                "data": base64.b64encode(image.data).decode(),
            },
            {"type": "text", "text": turn_text},
        ]
    messages: list[dict[str, Any]] = history + [{"role": "user", "content": user_content}]
    system = system_prompt(company.name if company else "our store")

    latest_attachment = (
        attachment_id
        or (
            await session.execute(
                select(Attachment.id)
                .where(Attachment.conversation_id == conversation.id)
                .order_by(Attachment.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    )
    ctx = ToolContext(
        session, actor.company_id, actor.user_id, actor.role, conversation.id, latest_attachment
    )

    usage = Usage()
    model_name = ""
    text_parts: list[str] = []
    tool_log: list[dict[str, Any]] = []
    llm_failed = False
    try:
        for _ in range(s.max_tool_iterations):
            final = None
            async for event in llm.stream(system=system, messages=messages, tools=TOOL_SPECS):
                if isinstance(event, TextDelta):
                    text_parts.append(event.text)
                    yield {"type": "token", "text": event.text}
                elif isinstance(event, StreamDone):
                    final = event.response
            assert final is not None
            usage = usage + final.usage
            model_name = final.model or model_name
            if final.stop_reason == "refusal" and not text_parts:
                text_parts.append(final.text)
                yield {"type": "token", "text": final.text}
            if not final.tool_calls:
                break
            messages.append(final.as_assistant_message())
            results = []
            for call in final.tool_calls:
                yield {"type": "tool", "name": call.name, "status": "running"}
                outcome = await execute_tool(ctx, call)
                results.append(outcome.result)
                tool_log.append(
                    {
                        "name": call.name,
                        "arguments": call.arguments,
                        "is_error": outcome.result.is_error,
                    }
                )
                if outcome.pending_action is not None:
                    pa = outcome.pending_action
                    yield {
                        "type": "pending_action",
                        "id": str(pa.id),
                        "tool": pa.tool_name,
                        "summary": pa.summary,
                    }
                if outcome.memory_fact:
                    yield {"type": "memory_saved", "fact": outcome.memory_fact}
            messages.append({"role": "tool_results", "results": results})
            if text_parts and not text_parts[-1].endswith(("\n", " ")):
                text_parts.append("\n\n")
    except LLMError as exc:
        log.error("llm_failed", error=str(exc))
        llm_failed = True
        text_parts.append(ERROR_TEXT)
        yield {"type": "token", "text": ERROR_TEXT}

    answer = "".join(text_parts).strip()
    answered = (not llm_failed) and bool(answer) and not is_idk(answer)
    citations = extract_citations(answer, chunks)
    tools_used = [t["name"] for t in tool_log]
    topic = await classify_topic(search_query, tools_used, has_image=image is not None)
    user_msg.topic = topic

    decision = esc.decide(
        sentiment=sentiment,
        asked_for_human=asked_for_human,
        answered=answered,
        used_tools=bool(tool_log) or image is not None,
        top_similarity=top_similarity,
        prior_failures=conversation.failure_count,
        min_similarity=s.escalation_min_retrieval_score,
        failure_threshold=s.escalation_failure_threshold,
    )
    if llm_failed:
        decision = esc.EscalationDecision(True, "llm_error", failure=True)
    if decision.failure:
        conversation.failure_count += 1
    if decision.escalate:
        await _escalate(session, actor, conversation, decision.reason or "unknown", question)
        answer = f"{answer}\n\n{HANDOFF_TEXT}".strip()
        yield {"type": "token", "text": f"\n\n{HANDOFF_TEXT}"}
        yield {"type": "escalated", "reason": decision.reason}

    model_name = model_name or s.llm_model
    cost = estimate_cost(model_name, usage)
    msg = Message(
        company_id=actor.company_id,
        conversation_id=conversation.id,
        role="assistant",
        content=answer,
        citations=citations,
        tool_calls=tool_log or None,
        retrieval_score=top_similarity,
        answered=answered,
        escalated=decision.escalate,
        input_tokens=usage.input_tokens + usage.cache_read_tokens + usage.cache_write_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=cost,
        latency_ms=int((time.perf_counter() - started) * 1000),
        request_id=request_id,
        language=language,
        topic=topic,
    )
    session.add(msg)
    conversation.total_input_tokens += msg.input_tokens
    conversation.total_output_tokens += msg.output_tokens
    conversation.total_cost_usd = Decimal(conversation.total_cost_usd or 0) + cost
    await session.flush()
    await refresh_conversation_summary(
        session, conversation, question, tools_used, decision.escalate
    )
    await session.commit()

    log.info(
        "chat_turn",
        conversation_id=str(conversation.id),
        model=model_name,
        input_tokens=msg.input_tokens,
        output_tokens=msg.output_tokens,
        cost_usd=str(cost),
        latency_ms=msg.latency_ms,
        top_similarity=round(top_similarity, 3),
        answered=answered,
        escalated=decision.escalate,
        tools=tools_used,
        language=language,
        topic=topic,
        channel=conversation.channel,
    )
    yield {
        "type": "done",
        "message_id": str(msg.id),
        "answer": answer,
        "citations": citations,
        "answered": answered,
        "escalated": decision.escalate,
        "escalation_reason": decision.reason,
        "retrieval_score": top_similarity,
        "language": language,
        "topic": topic,
        "attachment_id": str(attachment_id) if attachment_id else None,
        "usage": {
            "input_tokens": msg.input_tokens,
            "output_tokens": msg.output_tokens,
            "cost_usd": str(cost),
        },
    }
