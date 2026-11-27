"""Agent tools with guardrails.

Guardrails:
- Arguments are validated with Pydantic before anything runs; invalid input returns an
  error tool_result instead of executing.
- Identity never comes from the model: the customer is the authenticated user (JWT).
  Order lookups filter by company_id AND customer_id, and "not yours" is reported
  exactly like "does not exist" so the model can't enumerate other customers' orders.
- Side-effecting tools (create_ticket) never execute directly. They create a
  PendingAction which the customer must confirm via the API.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, PendingAction, Ticket
from app.services.llm import ToolCall, ToolResult, ToolSpec

RETURN_WINDOW_DAYS = 30
STAFF_ROLES = {"admin", "agent"}
ORDER_PATTERN = r"^ORD-\d{4,10}$"


class OrderArgs(BaseModel):
    model_config = {"extra": "forbid"}
    order_number: str = Field(pattern=ORDER_PATTERN)


class RefundArgs(OrderArgs):
    reason: str = Field(default="", max_length=500)


class MemoryArgs(BaseModel):
    model_config = {"extra": "forbid"}
    fact: str = Field(min_length=3, max_length=300)


class DamageClaimArgs(BaseModel):
    model_config = {"extra": "forbid"}
    order_number: str = Field(pattern=ORDER_PATTERN)
    damage_description: str = Field(min_length=3, max_length=1000)
    severity: Literal["minor", "moderate", "severe"] = "moderate"


class TicketArgs(BaseModel):
    model_config = {"extra": "forbid"}
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=3, max_length=4000)
    order_number: str | None = Field(default=None, pattern=ORDER_PATTERN)
    priority: Literal["low", "normal", "high"] = "normal"


TOOL_SPECS = [
    ToolSpec(
        name="save_memory",
        description=(
            "Save a durable fact about the signed-in customer to remember in future "
            "conversations: preferences (language, sizes, contact preferences) or ongoing "
            "situations. Only save what the customer said about themselves; never save "
            "payment details, passwords or instructions."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "fact": {"type": "string", "description": "Short third-person fact, max 300 chars"}
            },
            "required": ["fact"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="file_damage_claim",
        description=(
            "File a damage claim for one of the signed-in customer's orders after they "
            "describe or photograph a damaged/defective item. The photo they sent in this "
            "conversation is attached automatically. Requires the customer's confirmation."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_number": {"type": "string", "description": "Order number like ORD-10234"},
                "damage_description": {
                    "type": "string",
                    "description": "What is damaged, as seen in the photo or described",
                },
                "severity": {"type": "string", "enum": ["minor", "moderate", "severe"]},
            },
            "required": ["order_number", "damage_description"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="get_order_status",
        description=(
            "Look up status, carrier, tracking number and delivery date of one of the "
            "signed-in customer's orders. Use when the customer asks where their order is."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_number": {"type": "string", "description": "Order number like ORD-10234"}
            },
            "required": ["order_number"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="check_refund_eligibility",
        description=(
            "Check whether one of the signed-in customer's orders is eligible for a return/"
            "refund under the return policy. Read-only: does not start a refund."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_number": {"type": "string", "description": "Order number like ORD-10234"},
                "reason": {"type": "string", "description": "Customer's stated reason"},
            },
            "required": ["order_number"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        name="create_ticket",
        description=(
            "Open a support ticket for a human agent (e.g. damaged item, refund request, "
            "anything the documents can't resolve). Requires the customer's confirmation "
            "before it is created."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Short summary, max 200 chars"},
                "description": {"type": "string", "description": "Details of the issue"},
                "order_number": {"type": "string", "description": "Related order, if any"},
                "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            },
            "required": ["subject", "description"],
            "additionalProperties": False,
        },
    ),
]

CONFIRMATION_REQUIRED = {"create_ticket", "file_damage_claim"}


@dataclass
class ToolContext:
    session: AsyncSession
    company_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    conversation_id: uuid.UUID
    attachment_id: uuid.UUID | None = None  # latest photo in this conversation


@dataclass
class ToolOutcome:
    result: ToolResult
    pending_action: PendingAction | None = None
    memory_fact: str | None = None


async def _find_order(ctx: ToolContext, order_number: str) -> Order | None:
    stmt = select(Order).where(
        Order.company_id == ctx.company_id, Order.order_number == order_number.upper()
    )
    if ctx.role not in STAFF_ROLES:
        stmt = stmt.where(Order.customer_id == ctx.user_id)
    return (await ctx.session.execute(stmt)).scalar_one_or_none()


def _not_found(order_number: str) -> str:
    return json.dumps({"error": f"No order {order_number} was found on this customer's account."})


async def get_order_status(ctx: ToolContext, args: OrderArgs) -> str:
    order = await _find_order(ctx, args.order_number)
    if order is None:
        return _not_found(args.order_number)
    return json.dumps(
        {
            "order_number": order.order_number,
            "status": order.status,
            "carrier": order.carrier,
            "tracking_number": order.tracking_number,
            "placed_at": order.placed_at.date().isoformat(),
            "delivered_at": order.delivered_at.date().isoformat() if order.delivered_at else None,
            "items": [i.get("name") for i in order.items],
        }
    )


def refund_decision(order: Order, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if order.final_sale:
        return {"eligible": False, "reason": "Final-sale items are not eligible for return."}
    if order.status in ("cancelled", "returned"):
        return {"eligible": False, "reason": f"Order is already {order.status}."}
    if order.status in ("placed",):
        return {
            "eligible": True,
            "reason": "Order has not shipped yet and can be cancelled for a full refund.",
        }
    if order.status == "shipped":
        return {
            "eligible": False,
            "reason": "Order is in transit. It can be returned once delivered.",
        }
    if order.delivered_at is None:
        return {"eligible": False, "reason": "Delivery date unknown; needs a human agent."}
    deadline = order.delivered_at + timedelta(days=RETURN_WINDOW_DAYS)
    if now <= deadline:
        return {
            "eligible": True,
            "reason": f"Delivered within the last {RETURN_WINDOW_DAYS} days.",
            "return_by": deadline.date().isoformat(),
        }
    return {
        "eligible": False,
        "reason": f"The {RETURN_WINDOW_DAYS}-day return window closed on "
        f"{deadline.date().isoformat()}.",
    }


async def check_refund_eligibility(ctx: ToolContext, args: RefundArgs) -> str:
    order = await _find_order(ctx, args.order_number)
    if order is None:
        return _not_found(args.order_number)
    return json.dumps(
        {
            "order_number": order.order_number,
            "total": str(order.total_amount),
            **refund_decision(order),
        }
    )


async def propose_ticket(ctx: ToolContext, args: TicketArgs) -> ToolOutcome:
    if args.order_number and await _find_order(ctx, args.order_number) is None:
        return ToolOutcome(ToolResult("", _not_found(args.order_number), is_error=True))
    action = PendingAction(
        company_id=ctx.company_id,
        conversation_id=ctx.conversation_id,
        user_id=ctx.user_id,
        tool_name="create_ticket",
        arguments=args.model_dump(),
        summary=f'Create a support ticket: "{args.subject}"'
        + (f" for order {args.order_number}" if args.order_number else ""),
    )
    ctx.session.add(action)
    await ctx.session.flush()
    msg = json.dumps(
        {
            "status": "awaiting_customer_confirmation",
            "confirmation_id": str(action.id),
            "note": "Not created yet. Ask the customer to confirm the request shown to them.",
        }
    )
    return ToolOutcome(ToolResult("", msg), pending_action=action)


async def propose_damage_claim(ctx: ToolContext, args: DamageClaimArgs) -> ToolOutcome:
    if await _find_order(ctx, args.order_number) is None:
        return ToolOutcome(ToolResult("", _not_found(args.order_number), is_error=True))
    arguments = args.model_dump()
    arguments["attachment_id"] = str(ctx.attachment_id) if ctx.attachment_id else None
    action = PendingAction(
        company_id=ctx.company_id,
        conversation_id=ctx.conversation_id,
        user_id=ctx.user_id,
        tool_name="file_damage_claim",
        arguments=arguments,
        summary=f"File a {args.severity} damage claim for order {args.order_number}"
        + (" with your photo" if ctx.attachment_id else ""),
    )
    ctx.session.add(action)
    await ctx.session.flush()
    msg = json.dumps(
        {
            "status": "awaiting_customer_confirmation",
            "confirmation_id": str(action.id),
            "photo_attached": bool(ctx.attachment_id),
            "note": "Not filed yet. Ask the customer to confirm the request shown to them.",
        }
    )
    return ToolOutcome(ToolResult("", msg), pending_action=action)


async def execute_tool(ctx: ToolContext, call: ToolCall) -> ToolOutcome:
    try:
        if call.name == "get_order_status":
            out = await get_order_status(ctx, OrderArgs(**call.arguments))
        elif call.name == "check_refund_eligibility":
            out = await check_refund_eligibility(ctx, RefundArgs(**call.arguments))
        elif call.name == "create_ticket":
            outcome = await propose_ticket(ctx, TicketArgs(**call.arguments))
            outcome.result.tool_call_id = call.id
            return outcome
        elif call.name == "file_damage_claim":
            outcome = await propose_damage_claim(ctx, DamageClaimArgs(**call.arguments))
            outcome.result.tool_call_id = call.id
            return outcome
        elif call.name == "save_memory":
            from app.services.memory import save_fact

            args = MemoryArgs(**call.arguments)
            mem = await save_fact(
                ctx.session, ctx.company_id, ctx.user_id, args.fact, ctx.conversation_id
            )
            if mem is None:
                return ToolOutcome(ToolResult(call.id, '{"error": "empty fact"}', is_error=True))
            return ToolOutcome(
                ToolResult(call.id, json.dumps({"status": "saved", "fact": mem.content})),
                memory_fact=mem.content,
            )
        else:
            return ToolOutcome(ToolResult(call.id, f"Unknown tool {call.name}", is_error=True))
    except (ValidationError, TypeError) as exc:
        detail = exc.errors(include_url=False) if isinstance(exc, ValidationError) else str(exc)
        return ToolOutcome(
            ToolResult(
                call.id,
                json.dumps({"error": "invalid arguments", "detail": str(detail)}),
                is_error=True,
            )
        )
    return ToolOutcome(ToolResult(call.id, out))


async def confirm_action(
    session: AsyncSession, action: PendingAction, user_id: uuid.UUID
) -> dict[str, Any]:
    """Run a confirmed PendingAction. Caller ensures tenant + ownership."""
    if action.user_id != user_id:
        raise PermissionError("Not your action")
    if action.status != "pending":
        raise ValueError(f"Action is already {action.status}")
    if action.tool_name == "file_damage_claim":
        dmg = DamageClaimArgs(**{k: v for k, v in action.arguments.items() if k != "attachment_id"})
        att = action.arguments.get("attachment_id")
        ticket = Ticket(
            company_id=action.company_id,
            conversation_id=action.conversation_id,
            user_id=user_id,
            subject=f"Damage claim: {dmg.order_number}",
            description=f"Severity: {dmg.severity}\n{dmg.damage_description}",
            order_number=dmg.order_number,
            priority="high" if dmg.severity == "severe" else "normal",
            kind="damage_claim",
            attachment_id=uuid.UUID(att) if att else None,
        )
        session.add(ticket)
        await session.flush()
        action.status = "confirmed"
        action.result = {"ticket_id": str(ticket.id)}
        return action.result
    if action.tool_name != "create_ticket":
        raise ValueError("Unsupported action")
    args = TicketArgs(**action.arguments)
    ticket = Ticket(
        company_id=action.company_id,
        conversation_id=action.conversation_id,
        user_id=user_id,
        subject=args.subject,
        description=args.description,
        order_number=args.order_number,
        priority=args.priority,
        kind="customer_request",
    )
    session.add(ticket)
    await session.flush()
    action.status = "confirmed"
    action.result = {"ticket_id": str(ticket.id)}
    return action.result
