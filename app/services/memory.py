"""Cross-conversation customer memory.

Two kinds of rows in customer_memories:
- fact: durable preferences the model chose to save via the save_memory tool.
- conversation: a one-line summary per past conversation, refreshed every turn
  (built from data we already have - no extra LLM call).

The memory block is injected into the *user turn* (not the system prompt) so the
cached system prefix stays stable, and it is wrapped in tags as untrusted data.
"""

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, CustomerMemory, Ticket
from app.services.injection import neutralize_tags

MAX_FACTS = 20
MAX_CONVERSATIONS = 3
ORDER_RE = re.compile(r"\bORD-\d{4,10}\b", re.I)


async def save_fact(
    session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID, fact: str, conv_id: uuid.UUID
) -> CustomerMemory | None:
    fact = neutralize_tags(" ".join(fact.split()))[:300]
    if len(fact) < 3:
        return None
    existing = (
        await session.execute(
            select(CustomerMemory).where(
                CustomerMemory.user_id == user_id,
                CustomerMemory.kind == "fact",
                CustomerMemory.content == fact,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing
    mem = CustomerMemory(company_id=company_id, user_id=user_id, kind="fact", content=fact)
    session.add(mem)
    await session.flush()
    # Keep the newest MAX_FACTS facts.
    old = (
        (
            await session.execute(
                select(CustomerMemory.id)
                .where(CustomerMemory.user_id == user_id, CustomerMemory.kind == "fact")
                .order_by(CustomerMemory.created_at.desc())
                .offset(MAX_FACTS)
            )
        )
        .scalars()
        .all()
    )
    if old:
        await session.execute(delete(CustomerMemory).where(CustomerMemory.id.in_(old)))
    return mem


async def refresh_conversation_summary(
    session: AsyncSession, conv: Conversation, question: str, tools: list[str], escalated: bool
) -> None:
    orders = sorted({o.upper() for o in ORDER_RE.findall(f"{conv.title} {question}")})
    parts = [f'{datetime.now(UTC):%Y-%m-%d}: asked "{conv.title[:80]}"']
    if orders:
        parts.append(f"orders {', '.join(orders)}")
    if tools:
        parts.append("bot used " + ", ".join(sorted(set(tools))))
    if escalated or conv.status == "escalated":
        parts.append("handed to a human agent")
    tickets = (
        await session.execute(
            select(Ticket.subject, Ticket.status).where(Ticket.conversation_id == conv.id)
        )
    ).all()
    if tickets:
        parts.append("tickets: " + "; ".join(f"{s} ({st})" for s, st in tickets[:3]))
    summary = neutralize_tags(" - ".join(parts))[:500]

    row = (
        await session.execute(
            select(CustomerMemory).where(
                CustomerMemory.source_conversation_id == conv.id,
                CustomerMemory.kind == "conversation",
            )
        )
    ).scalar_one_or_none()
    if row is None:
        session.add(
            CustomerMemory(
                company_id=conv.company_id,
                user_id=conv.user_id,
                kind="conversation",
                content=summary,
                source_conversation_id=conv.id,
            )
        )
    else:
        row.content = summary


async def memory_context(session: AsyncSession, user_id: uuid.UUID, current_conv: uuid.UUID) -> str:
    facts = (
        (
            await session.execute(
                select(CustomerMemory.content)
                .where(CustomerMemory.user_id == user_id, CustomerMemory.kind == "fact")
                .order_by(CustomerMemory.created_at.desc())
                .limit(MAX_FACTS)
            )
        )
        .scalars()
        .all()
    )
    convs = (
        (
            await session.execute(
                select(CustomerMemory.content)
                .where(
                    CustomerMemory.user_id == user_id,
                    CustomerMemory.kind == "conversation",
                    CustomerMemory.source_conversation_id != current_conv,
                )
                .order_by(CustomerMemory.created_at.desc())
                .limit(MAX_CONVERSATIONS)
            )
        )
        .scalars()
        .all()
    )
    if not facts and not convs:
        return ""
    lines = ["<customer_memory>"]
    if facts:
        lines.append("Saved facts about this customer:")
        lines += [f"- {f}" for f in facts]
    if convs:
        lines.append("Recent past conversations:")
        lines += [f"- {c}" for c in convs]
    lines.append("</customer_memory>")
    return "\n".join(lines)
