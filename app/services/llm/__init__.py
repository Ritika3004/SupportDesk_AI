from functools import lru_cache

from app.core.config import get_settings
from app.services.llm.base import (
    LLMError,
    LLMResponse,
    StreamDone,
    TextDelta,
    ToolCall,
    ToolResult,
    ToolSpec,
    Usage,
)
from app.services.llm.resilient import ResilientLLM


def build_llm(provider: str | None = None) -> ResilientLLM:
    s = get_settings()
    name = provider or s.llm_provider
    if name == "fake":
        from app.services.llm.fake_provider import FakeProvider

        impl = FakeProvider()
    elif name == "anthropic":
        from app.services.llm.anthropic_provider import AnthropicProvider

        impl = AnthropicProvider(s)
    else:  # pragma: no cover - guarded by Settings Literal
        raise ValueError(f"Unknown LLM provider {name}")
    return ResilientLLM(impl, timeout_s=s.llm_timeout_seconds, max_retries=s.llm_max_retries)


@lru_cache
def get_llm() -> ResilientLLM:
    return build_llm()


__all__ = [
    "LLMError",
    "LLMResponse",
    "ResilientLLM",
    "StreamDone",
    "TextDelta",
    "ToolCall",
    "ToolResult",
    "ToolSpec",
    "Usage",
    "build_llm",
    "get_llm",
]
