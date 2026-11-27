"""Email and WhatsApp channels.

Inbound: a provider webhook (any inbound-parse service for email, Twilio for WhatsApp)
posts the customer's message; we map the sender to a customer, continue their open
conversation on that channel, run the same agent turn as the web chat, and reply.

Outbound: SMTP / Twilio REST when configured; otherwise the reply is recorded in the
outbox (status "logged") so the flow can be demoed without accounts. WhatsApp webhook
replies are returned inline as TwiML (status "twiml").

Side-effecting actions still need confirmation: the customer replies YES or NO.
"""

import asyncio
import base64
import hashlib
import hmac
import re
import secrets
import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from xml.sax.saxutils import escape

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import hash_password
from app.models import Company, Conversation, OutboundMessage, PendingAction, User
from app.services.chat import Actor, run_turn
from app.services.tools import confirm_action

log = get_logger(__name__)
CITATION_RE = re.compile(r"\s?\[\d{1,2}\]")
YES = {"yes", "y", "confirm", "ok", "si", "sí", "haan", "ha", "oui", "ja"}
NO = {"no", "n", "cancel", "stop", "nahi", "non", "nein"}
CONVERSATION_WINDOW = timedelta(days=7)


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"[^\d+]", "", raw.replace("whatsapp:", ""))
    return digits if digits.startswith("+") else f"+{digits}"


def plain_text(answer: str, citations: list[dict]) -> str:
    """Channels without rich UI: drop [n] markers, list sources at the end."""
    text = CITATION_RE.sub("", answer).strip()
    sources = sorted({c["filename"] for c in citations})
    if sources:
        text += "\n\nSources: " + ", ".join(sources)
    return text


def verify_inbound_token(company: Company, token: str | None) -> bool:
    return bool(token) and hmac.compare_digest(company.inbound_token, token or "")


def verify_twilio_signature(url: str, params: dict[str, str], signature: str | None) -> bool:
    """Twilio request validation: base64(HMAC-SHA1(auth_token, url + sorted k+v))."""
    token = get_settings().twilio_auth_token
    if not token:
        return True  # not configured: rely on the URL token only
    payload = url + "".join(k + params[k] for k in sorted(params))
    digest = hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature or "")


async def _customer(
    session: AsyncSession, company_id: uuid.UUID, channel: str, sender: str
) -> User:
    if channel == "email":
        email = sender.strip().lower()
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        phone = None
    else:
        phone = normalize_phone(sender)
        user = (await session.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
        email = f"whatsapp{phone.lstrip('+')}@whatsapp.invalid"
    if user is None:
        user = User(
            company_id=company_id,
            email=email,
            phone=phone,
            full_name="",
            role="customer",
            hashed_password=hash_password(secrets.token_urlsafe(16)),
        )
        session.add(user)
        await session.flush()
    return user


async def _conversation(session: AsyncSession, user: User, channel: str) -> Conversation:
    since = datetime.now(UTC) - CONVERSATION_WINDOW
    conv = (
        await session.execute(
            select(Conversation)
            .where(
                Conversation.user_id == user.id,
                Conversation.channel == channel,
                Conversation.status != "closed",
                Conversation.updated_at >= since,
            )
            .order_by(Conversation.updated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(company_id=user.company_id, user_id=user.id, channel=channel)
        session.add(conv)
        await session.flush()
    return conv


async def _confirmation_reply(
    session: AsyncSession, conv: Conversation, user: User, text: str
) -> str | None:
    word = text.strip().lower().strip(".!")
    if word not in YES | NO:
        return None
    action = (
        await session.execute(
            select(PendingAction)
            .where(PendingAction.conversation_id == conv.id, PendingAction.status == "pending")
            .order_by(PendingAction.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if action is None:
        return None
    if word in NO:
        action.status = "cancelled"
        return "Okay, I've cancelled that request."
    result = await confirm_action(session, action, user.id)
    return f"Done - your request was submitted (reference {result['ticket_id'][:8]})."


async def handle_inbound(
    session: AsyncSession,
    company: Company,
    channel: str,
    sender: str,
    text: str,
    subject: str | None = None,
) -> dict[str, Any]:
    """Run one inbound customer message through the agent. Returns reply metadata."""
    text = (text or "").strip()
    if channel == "email":
        # Drop quoted history from email replies.
        text = re.split(r"\n\s*(?:On .+ wrote:|-----Original Message-----|>)", text, maxsplit=1)[
            0
        ].strip()
        clean_subject = re.sub(r"^(re|fwd?):\s*", "", (subject or "").strip(), flags=re.I)
        if clean_subject and clean_subject.lower() not in text.lower():
            text = f"{clean_subject}\n\n{text}" if text else clean_subject
    if not text:
        text = "(empty message)"

    user = await _customer(session, company.id, channel, sender)
    conv = await _conversation(session, user, channel)
    actor = Actor(user_id=user.id, company_id=company.id, role="customer")

    reply = await _confirmation_reply(session, conv, user, text)
    if reply is not None:
        from app.models import Message

        session.add(
            Message(company_id=company.id, conversation_id=conv.id, role="user", content=text)
        )
        session.add(
            Message(company_id=company.id, conversation_id=conv.id, role="assistant", content=reply)
        )
        await session.commit()
        return {"conversation_id": str(conv.id), "reply": reply, "escalated": False}

    done: dict[str, Any] = {}
    pending: list[str] = []
    async for ev in run_turn(session, actor, conv, text):
        if ev["type"] == "done":
            done = ev
        elif ev["type"] == "pending_action":
            pending.append(ev["summary"])
    reply = plain_text(done.get("answer", ""), done.get("citations", []))
    for summary in pending:
        reply += f"\n\nPlease reply YES to confirm or NO to cancel: {summary}."
    return {
        "conversation_id": str(conv.id),
        "reply": reply,
        "escalated": bool(done.get("escalated")),
        "to": user.phone if channel == "whatsapp" else user.email,
    }


# ------------------------------------------------------------------ outbound
def _send_smtp(to: str, subject: str, body: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host or "", s.smtp_port, timeout=20) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password or "")
        smtp.send_message(msg)


async def _send_twilio(to_phone: str, body: str) -> None:
    s = get_settings()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json"
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            url,
            auth=(s.twilio_account_sid or "", s.twilio_auth_token or ""),
            data={
                "From": s.twilio_whatsapp_from or "",
                "To": f"whatsapp:{to_phone}",
                "Body": body[:1600],
            },
        )
        r.raise_for_status()


def channel_status() -> dict[str, bool]:
    s = get_settings()
    return {
        "smtp_configured": bool(s.smtp_host),
        "twilio_configured": bool(
            s.twilio_account_sid and s.twilio_auth_token and s.twilio_whatsapp_from
        ),
    }


async def deliver(
    session: AsyncSession,
    company_id: uuid.UUID,
    conversation_id: uuid.UUID | None,
    channel: str,
    to: str,
    body: str,
    subject: str | None = None,
    *,
    inline_twiml: bool = False,
) -> OutboundMessage:
    """Send (or record) an outbound message and log it in the outbox."""
    status, error = "logged", None
    configured = channel_status()
    try:
        if channel == "whatsapp" and inline_twiml:
            status = "twiml"
        elif channel == "email" and configured["smtp_configured"]:
            await asyncio.to_thread(_send_smtp, to, subject or "Your support request", body)
            status = "sent"
        elif channel == "whatsapp" and configured["twilio_configured"]:
            await _send_twilio(to, body)
            status = "sent"
    except Exception as exc:  # noqa: BLE001 - provider errors are recorded, not raised
        status, error = "failed", str(exc)[:500]
        log.warning("outbound_failed", channel=channel, error=error)
    out = OutboundMessage(
        company_id=company_id,
        conversation_id=conversation_id,
        channel=channel,
        to=to,
        subject=subject,
        body=body,
        status=status,
        error=error,
    )
    session.add(out)
    await session.flush()
    return out


def twiml(body: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(body[:1600])}</Message></Response>'
