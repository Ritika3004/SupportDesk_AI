"""Anthropic (Claude) implementation of the LLMProvider protocol."""

from collections.abc import AsyncIterator
from typing import Any

import anthropic

from app.core.config import Settings
from app.services.llm.base import (
    LLMError,
    LLMResponse,
    RetryableLLMError,
    StreamDone,
    StreamEvent,
    TextDelta,
    ToolCall,
    ToolSpec,
    Usage,
)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
REFUSAL_TEXT = (
    "I'm sorry, I can't help with that request. I'll connect you with a member of our team."
)


def _to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m["role"]
        if role == "tool_results":
            out.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": r.tool_call_id,
                            "content": r.content,
                            "is_error": r.is_error,
                        }
                        for r in m["results"]
                    ],
                }
            )
        elif role == "assistant" and "raw" in m:
            # Replay the in-loop assistant turn verbatim (thinking + tool_use blocks unchanged).
            out.append({"role": "assistant", "content": m["raw"]})
        elif isinstance(m["content"], list):
            out.append({"role": role, "content": [_block(b) for b in m["content"]]})
        else:
            out.append({"role": role, "content": m["content"]})
    return out


def _block(b: dict[str, Any]) -> dict[str, Any]:
    """Neutral content block -> Anthropic content block."""
    if b["type"] == "image":
        return {
            "type": "image",
            "source": {"type": "base64", "media_type": b["media_type"], "data": b["data"]},
        }
    return {"type": "text", "text": b["text"]}


def _map_error(exc: Exception) -> LLMError:
    if isinstance(exc, anthropic.RateLimitError | anthropic.APIConnectionError):
        return RetryableLLMError(str(exc))
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code >= 500 or exc.status_code in (408, 409, 529):
            return RetryableLLMError(str(exc))
        return LLMError(f"{exc.status_code}: {exc.message}")
    return LLMError(str(exc))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings):
        self.settings = settings
        # Retries are handled by ResilientLLM so behaviour is identical across providers.
        self.client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key or None,
            max_retries=0,
            timeout=settings.llm_timeout_seconds,
        )

    def _params(
        self,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec] | None,
        max_tokens: int | None,
        model: str | None,
        effort: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": model or self.settings.llm_model,
            "max_tokens": max_tokens or self.settings.llm_max_tokens,
            # System prompt is static per deployment -> cacheable prefix.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": _to_anthropic_messages(messages),
            "output_config": {"effort": effort or self.settings.llm_effort},
        }
        if tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]
        if self.settings.llm_refusal_fallback:
            params["betas"] = [FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params

    def _messages_api(self) -> Any:
        if self.settings.llm_refusal_fallback:
            return self.client.beta.messages
        return self.client.messages

    @staticmethod
    def _to_response(msg: Any) -> LLMResponse:
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        raw: list[dict[str, Any]] = []
        for block in msg.content:
            raw.append(block.to_dict())
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input)))
        u = msg.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        text = "".join(text_parts)
        stop = msg.stop_reason or "end_turn"
        if stop == "refusal":
            text, calls = REFUSAL_TEXT, []
        elif stop == "max_tokens":
            calls = []  # a truncated tool input must never be executed
        return LLMResponse(
            text=text,
            tool_calls=calls,
            stop_reason=stop,
            usage=usage,
            model=msg.model,
            provider="anthropic",
            raw_content=raw,
        )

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
        params = self._params(system, messages, tools, max_tokens, model, effort)
        try:
            async with self._messages_api().stream(**params) as stream:
                msg = await stream.get_final_message()
        except anthropic.APIError as exc:
            raise _map_error(exc) from exc
        return self._to_response(msg)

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
        params = self._params(system, messages, tools, max_tokens, model, effort)
        try:
            async with self._messages_api().stream(**params) as stream:
                async for event in stream:
                    if event.type == "text":
                        yield TextDelta(event.text)
                msg = await stream.get_final_message()
        except anthropic.APIError as exc:
            raise _map_error(exc) from exc
        yield StreamDone(self._to_response(msg))
