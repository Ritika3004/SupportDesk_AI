"""Deterministic offline provider.

Lets the full pipeline (RAG, citations, tools, escalation, eval harness) run in tests
and CI without an API key. It is intentionally simple: extractive answers from the
best-overlapping retrieved document, and keyword-triggered tool calls.
"""

import json
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

from app.services.llm.base import (
    LLMResponse,
    StreamDone,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolSpec,
    Usage,
)
from app.services.text import content_words

DOC_RE = re.compile(r'<document index="(\d+)"[^>]*>(.*?)</document>', re.S)
QUESTION_RE = re.compile(r"<customer_question>(.*?)</customer_question>", re.S)
ORDER_RE = re.compile(r"\bORD-\d{4,}\b", re.I)
IDK = "I don't know based on our help center documents."


def _last_question(messages: list[dict[str, Any]]) -> tuple[str, str, bool]:
    """(question, full user text, has_image) of the latest real user turn."""
    for m in reversed(messages):
        if m["role"] != "user":
            continue
        content = m.get("content")
        has_image = False
        if isinstance(content, list):
            has_image = any(b.get("type") == "image" for b in content)
            content = "\n".join(b["text"] for b in content if b.get("type") == "text")
        if isinstance(content, str):
            q = QUESTION_RE.search(content)
            return (q.group(1).strip() if q else content), content, has_image
    return "", "", False


def _call(name: str, args: dict[str, Any]) -> ToolCall:
    return ToolCall(id=f"fake_{uuid.uuid4().hex[:8]}", name=name, arguments=args)


def _best_sentence(question: str, docs: list[tuple[str, str]]) -> tuple[str, str] | None:
    q_words = content_words(question)
    best: tuple[float, str, str] | None = None
    for idx, body in docs:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", body):
            words = content_words(sent)
            if not words:
                continue
            overlap = len(q_words & words) / max(len(q_words), 1)
            if best is None or overlap > best[0]:
                best = (overlap, idx, sent.strip())
    if best is None or best[0] < 0.25:
        return None
    return best[1], best[2]


class FakeProvider:
    name = "fake"

    def _respond(self, messages: list[dict[str, Any]], tools: list[ToolSpec] | None) -> LLMResponse:
        usage = Usage(input_tokens=sum(len(str(m)) for m in messages) // 4, output_tokens=40)
        last = messages[-1] if messages else {}

        if last.get("role") == "tool_results":
            if all('"saved"' in r.content for r in last["results"]):
                text = "Got it - I'll remember that for next time."
            else:
                summary = "; ".join(r.content for r in last["results"])
                text = f"Here is what I found: {summary}"
            return LLMResponse(text=text, usage=usage, model="fake", provider="fake")

        question, full, has_image = _last_question(messages)
        tool_names = {t.name for t in tools or []}
        order = ORDER_RE.search(question)
        q = question.lower()
        call: ToolCall | None = None
        if tool_names:
            if "save_memory" in tool_names and re.search(
                r"\bremember\b|\bmy (shoe |clothing )?size is\b", q
            ):
                call = _call("save_memory", {"fact": question[:200]})
            elif "file_damage_claim" in tool_names and order and (has_image or "damaged" in q):
                call = _call(
                    "file_damage_claim",
                    {
                        "order_number": order.group(0).upper(),
                        "damage_description": question[:300] or "Damage shown in photo",
                        "severity": "moderate",
                    },
                )
            elif "create_ticket" in tool_names and ("ticket" in q or "speak to" in q):
                call = ToolCall(
                    id=f"fake_{uuid.uuid4().hex[:8]}",
                    name="create_ticket",
                    arguments={
                        "subject": question[:80],
                        "description": question,
                        **({"order_number": order.group(0).upper()} if order else {}),
                    },
                )
            elif order and ("refund" in q or "return" in q):
                call = ToolCall(
                    id=f"fake_{uuid.uuid4().hex[:8]}",
                    name="check_refund_eligibility",
                    arguments={"order_number": order.group(0).upper(), "reason": question[:200]},
                )
            elif order:
                call = ToolCall(
                    id=f"fake_{uuid.uuid4().hex[:8]}",
                    name="get_order_status",
                    arguments={"order_number": order.group(0).upper()},
                )
        if call:
            raw = [{"type": "fake_tool_use", "call": json.dumps(call.__dict__)}]
            return LLMResponse(
                text="",
                tool_calls=[call],
                stop_reason="tool_use",
                usage=usage,
                model="fake",
                provider="fake",
                raw_content=raw,
            )

        if has_image:
            text = (
                "Thanks for the photo - I can see the item looks damaged. "
                "Please send your order number (like ORD-10001) and I'll file a damage claim."
            )
            return LLMResponse(text=text, usage=usage, model="fake", provider="fake")

        docs = DOC_RE.findall(full)
        hit = _best_sentence(question, docs)
        text = IDK if hit is None else f"{hit[1]} [{hit[0]}]"
        return LLMResponse(text=text, usage=usage, model="fake", provider="fake")

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> LLMResponse:
        return self._respond(messages, tools)

    async def stream(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        resp = self._respond(messages, tools)
        for word in re.findall(r"\S+\s*", resp.text):
            yield TextDelta(word)
        yield StreamDone(resp)
