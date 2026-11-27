"""Topic classification for analytics.

Order: tool usage (strongest signal) -> keyword rules -> embedding similarity to
topic prototypes -> "other". No LLM call, so it is free and deterministic.
"""

import math
import re

from app.services.embeddings import get_embedder

TOPICS: dict[str, tuple[str, list[str], str]] = {
    # key: (label, keywords, prototype sentence for embedding fallback)
    "order_status": (
        "Order status",
        ["where is my order", "tracking", "track", "order status", "not arrived", "hasn't arrived",
         "delivery date", "when will", "shipped yet", "late", "delayed"],
        "Where is my order? What is the tracking status and when will it arrive?",
    ),
    "returns_refunds": (
        "Returns & refunds",
        ["return", "refund", "exchange", "send back", "money back", "store credit", "cancel"],
        "How do I return an item, get a refund or exchange a size?",
    ),
    "shipping": (
        "Shipping & delivery",
        ["shipping", "ship to", "delivery", "express", "next-day", "international", "carrier",
         "dhl", "ups", "usps", "address", "duties", "p.o. box"],
        "How much does shipping cost, how long does delivery take, do you ship internationally?",
    ),
    "payments_billing": (
        "Payments & billing",
        ["payment", "pay", "charge", "charged", "card", "paypal", "klarna", "promo", "coupon",
         "discount", "invoice", "tax", "billing", "installment"],
        "Which payment methods do you accept, why was I charged, can I use a promo code?",
    ),
    "damage_warranty": (
        "Damage & warranty",
        ["damaged", "broken", "defect", "defective", "warranty", "repair", "torn", "ripped",
         "wrong item", "missing item", "faulty"],
        "My item arrived damaged or broken, is it covered by warranty or repair?",
    ),
    "account": (
        "Account & loyalty",
        ["account", "password", "login", "sign in", "loyalty", "points", "rewards", "unsubscribe",
         "delete my", "email address", "privacy"],
        "I can't log in, how do I reset my password, how do loyalty points work?",
    ),
}  # fmt: skip
OTHER = ("other", "Other")
TOOL_TOPICS = {
    "get_order_status": "order_status",
    "check_refund_eligibility": "returns_refunds",
    "file_damage_claim": "damage_warranty",
}
_prototypes: dict[str, list[float]] | None = None


def topic_label(key: str | None) -> str:
    if key in TOPICS:
        return TOPICS[key][0]
    return OTHER[1]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


async def classify_topic(
    text: str, tools_used: list[str] | None = None, has_image: bool = False
) -> str:
    for tool in tools_used or []:
        if tool in TOOL_TOPICS:
            return TOOL_TOPICS[tool]
    if has_image:
        return "damage_warranty"
    lower = text.lower()
    scores = {
        key: sum(1 for kw in kws if re.search(rf"\b{re.escape(kw)}", lower))
        for key, (_, kws, _) in TOPICS.items()
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] > 0:
        return best

    global _prototypes
    embedder = get_embedder()
    if _prototypes is None:
        keys = list(TOPICS)
        vecs = await embedder.embed_documents([TOPICS[k][2] for k in keys])
        _prototypes = dict(zip(keys, vecs, strict=True))
    q = await embedder.embed_query(text)
    key, sim = max(((k, _cos(q, v)) for k, v in _prototypes.items()), key=lambda kv: kv[1])
    return key if sim >= 0.55 else OTHER[0]
