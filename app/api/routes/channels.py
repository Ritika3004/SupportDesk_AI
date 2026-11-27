"""Inbound webhooks for the email and WhatsApp channels.

Authenticated by the per-company secret token in the URL (and, for WhatsApp, the
Twilio request signature when TWILIO_AUTH_TOKEN is configured).
"""

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import system_session, tenant_session
from app.core.ratelimit import enforce_rate_limit
from app.models import Company
from app.services.channels import (
    deliver,
    handle_inbound,
    normalize_phone,
    twiml,
    verify_inbound_token,
    verify_twilio_signature,
)

router = APIRouter(prefix="/channels", tags=["channels"])


class EmailIn(BaseModel):
    model_config = {"populate_by_name": True}
    sender: str = Field(alias="from", min_length=3, max_length=320)
    subject: str | None = Field(default=None, max_length=300)
    text: str = Field(default="", max_length=20_000)


async def _company(slug: str, token: str | None) -> Company:
    async with system_session() as session:
        company = (
            await session.execute(select(Company).where(Company.slug == slug))
        ).scalar_one_or_none()
    if company is None or not verify_inbound_token(company, token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid channel token")
    return company


@router.post("/{slug}/email")
async def inbound_email(slug: str, body: EmailIn, token: str | None = None) -> dict:
    company = await _company(slug, token)
    sender = body.sender.split("<")[-1].rstrip(">").strip().lower()
    await enforce_rate_limit(f"email:{company.id}:{sender}", 20)
    async with tenant_session(company.id) as db:
        result = await handle_inbound(db, company, "email", sender, body.text, body.subject)
        out = await deliver(
            db, company.id, result["conversation_id"], "email", sender, result["reply"],
            subject=f"Re: {body.subject or 'Your message'}",
        )  # fmt: skip
        await db.commit()
    return {
        "conversation_id": result["conversation_id"],
        "reply": result["reply"],
        "delivery": out.status,
    }


@router.post("/{slug}/whatsapp")
async def inbound_whatsapp(slug: str, request: Request, token: str | None = None) -> Response:
    company = await _company(slug, token)
    form = {k: str(v) for k, v in (await request.form()).items()}
    url = f"{get_settings().public_base_url.rstrip('/')}{request.url.path}?{request.url.query}"
    if not verify_twilio_signature(url, form, request.headers.get("X-Twilio-Signature")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid Twilio signature")
    sender, text = form.get("From", ""), form.get("Body", "")
    if not sender:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing From")
    phone = normalize_phone(sender)
    await enforce_rate_limit(f"wa:{company.id}:{phone}", 20)
    async with tenant_session(company.id) as db:
        result = await handle_inbound(db, company, "whatsapp", phone, text)
        await deliver(
            db,
            company.id,
            result["conversation_id"],
            "whatsapp",
            phone,
            result["reply"],
            inline_twiml=True,
        )
        await db.commit()
    return Response(twiml(result["reply"]), media_type="application/xml")
