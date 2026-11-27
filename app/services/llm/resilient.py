"""Timeouts + retries with exponential backoff, independent of provider."""

import asyncio
import random
from collections.abc import AsyncIterator
from typing import Any

from app.core.logging import get_logger
from app.services.llm.base import (
    LLMError,
    LLMProvider,
    LLMResponse,
    RetryableLLMError,
    StreamEvent,
    ToolSpec,
)

log = get_logger(__name__)


class ResilientLLM:
    def __init__(
        self,
        provider: LLMProvider,
        *,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        base_delay_s: float = 0.5,
        max_delay_s: float = 8.0,
    ):
        self.provider = provider
        self.name = provider.name
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.base_delay_s = base_delay_s
        self.max_delay_s = max_delay_s

    def _delay(self, attempt: int) -> float:
        return min(self.base_delay_s * 2**attempt, self.max_delay_s) + random.uniform(0, 0.25)

    async def complete(self, **kwargs: Any) -> LLMResponse:
        attempt = 0
        while True:
            try:
                return await asyncio.wait_for(
                    self.provider.complete(**kwargs), timeout=self.timeout_s
                )
            except (RetryableLLMError, TimeoutError) as exc:
                if attempt >= self.max_retries:
                    raise LLMError(f"LLM call failed after {attempt + 1} attempts: {exc}") from exc
                delay = self._delay(attempt)
                log.warning(
                    "llm_retry", attempt=attempt + 1, delay_s=round(delay, 2), error=str(exc)
                )
                await asyncio.sleep(delay)
                attempt += 1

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
        """Retry only if the failure happens before the first event reached the caller."""
        attempt = 0
        while True:
            emitted = False
            agen = self.provider.stream(
                system=system,
                messages=messages,
                tools=tools,
                max_tokens=max_tokens,
                model=model,
                effort=effort,
            )
            try:
                while True:
                    try:
                        # Per-event idle timeout: a stalled stream fails instead of hanging.
                        event = await asyncio.wait_for(anext(agen), timeout=self.timeout_s)
                    except StopAsyncIteration:
                        return
                    emitted = True
                    yield event
            except (RetryableLLMError, TimeoutError) as exc:
                if emitted or attempt >= self.max_retries:
                    raise LLMError(f"LLM stream failed: {exc}") from exc
                delay = self._delay(attempt)
                log.warning("llm_stream_retry", attempt=attempt + 1, delay_s=round(delay, 2))
                await asyncio.sleep(delay)
                attempt += 1
            finally:
                await agen.aclose()
