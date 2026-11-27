import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterCompanyIn(BaseModel):
    company_name: str = Field(min_length=2, max_length=200)
    company_slug: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    admin_email: EmailStr
    admin_password: str = Field(min_length=8, max_length=128)
    admin_name: str = ""


class LoginIn(BaseModel):
    company_slug: str
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: uuid.UUID
    company_id: uuid.UUID


class UserCreateIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = ""
    role: Literal["admin", "agent", "customer"] = "customer"


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: str


class DocumentOut(ORM):
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    error: str | None
    num_chunks: int
    created_at: datetime


class ImageIn(BaseModel):
    media_type: Literal["image/jpeg", "image/png", "image/webp", "image/gif"]
    data: str = Field(max_length=7_000_000, description="base64, no data: prefix")
    filename: str | None = Field(default=None, max_length=200)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    image: ImageIn | None = None
    channel: Literal["web", "widget"] = "web"


class GuestIn(BaseModel):
    company_slug: str = Field(min_length=2, max_length=100)
    name: str | None = Field(default=None, max_length=100)


class CloseIn(BaseModel):
    score: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, max_length=2000)


class MemoryOut(ORM):
    id: uuid.UUID
    kind: str
    content: str
    created_at: datetime


class GapDraftIn(BaseModel):
    questions: list[str] = Field(min_length=1, max_length=50)


class GapPublishIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=10, max_length=50_000)
    questions: list[str] = Field(default_factory=list, max_length=200)


class SimulateIn(BaseModel):
    channel: Literal["email", "whatsapp"]
    sender: str = Field(min_length=3, max_length=320)
    subject: str | None = Field(default=None, max_length=300)
    text: str = Field(min_length=1, max_length=4000)


class OutboundOut(ORM):
    id: uuid.UUID
    channel: str
    to: str
    subject: str | None
    body: str
    status: str
    error: str | None = None
    created_at: datetime
    conversation_id: uuid.UUID | None


class MessageOut(ORM):
    id: uuid.UUID
    role: str
    content: str
    citations: list | None
    tool_calls: list | None
    answered: bool | None
    escalated: bool
    retrieval_score: float | None = None
    latency_ms: int | None = None
    feedback_rating: int | None
    feedback_comment: str | None = None
    language: str | None = None
    topic: str | None = None
    attachment_id: uuid.UUID | None = None
    created_at: datetime


class ConversationOut(ORM):
    id: uuid.UUID
    title: str
    status: str
    escalation_reason: str | None
    total_input_tokens: int
    total_output_tokens: int
    total_cost_usd: Decimal
    created_at: datetime
    updated_at: datetime | None = None
    customer_email: str | None = None
    last_message: str | None = None
    channel: str = "web"
    language: str | None = None
    csat_score: int | None = None
    csat_comment: str | None = None


class PendingActionOut(ORM):
    id: uuid.UUID
    tool_name: str
    summary: str
    status: str


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    pending_actions: list[PendingActionOut] = []


class AgentReplyIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class TicketUpdateIn(BaseModel):
    status: Literal["open", "in_progress", "resolved", "closed"]


class OrderOut(ORM):
    id: uuid.UUID
    order_number: str
    status: str
    items: list
    total_amount: Decimal
    currency: str
    carrier: str | None
    tracking_number: str | None
    placed_at: datetime
    delivered_at: datetime | None
    final_sale: bool
    customer_email: str | None = None


class FeedbackIn(BaseModel):
    rating: Literal[1, -1]
    comment: str | None = Field(default=None, max_length=2000)


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


class TicketOut(ORM):
    id: uuid.UUID
    conversation_id: uuid.UUID | None
    subject: str
    description: str
    order_number: str | None
    priority: str
    kind: str
    status: str
    attachment_id: uuid.UUID | None = None
    created_at: datetime
