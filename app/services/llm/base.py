"""Provider-neutral LLM types.

Conversation messages use a small neutral format so providers are swappable:
  {"role": "user", "content": str | [{"type": "text", "text": ...},
                                     {"type": "image", "media_type": ..., "data": <base64>}]}
  {"role": "assistant", "content": str}                      # past turns (text only)
  {"role": "assistant", "raw": [...], "provider": "<name>"}  # in-loop turn, replayed verbatim
  {"role": "tool_results", "results": [ToolResult, ...]}
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolResult:
    tool_call_id: str
    content: str
    is_error: bool = False


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
        )


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    provider: str = ""
    raw_content: list[dict[str, Any]] = field(default_factory=list)

    def as_assistant_message(self) -> dict[str, Any]:
        return {"role": "assistant", "raw": self.raw_content, "provider": self.provider}


@dataclass
class TextDelta:
    text: str


@dataclass
class StreamDone:
    response: LLMResponse


StreamEvent = TextDelta | StreamDone


class LLMError(Exception):
    """Non-retryable provider error."""


class RetryableLLMError(LLMError):
    """Rate limit, overload, connection failure, 5xx."""


class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> LLMResponse: ...

    def stream(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
        effort: str | None = None,
    ) -> AsyncIterator[StreamEvent]: ...
