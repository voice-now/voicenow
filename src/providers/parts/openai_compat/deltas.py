"""Stream chunks to ``LLMDelta`` and transport failures to typed provider errors.

Imported by ``src.providers.openai_compat``; see the package docstring of
``src.providers.parts.openai_compat``.
"""
from __future__ import annotations

from typing import Any

import httpx

from src.providers.base import ProviderError, ProviderTimeout, ProviderUnavailable
from src.providers.llm import LLMDelta, LLMToolCall

from src.providers.parts.openai_compat.wire import _parse_tool_arguments


def _delta_of(chunk: str | dict[str, Any]) -> LLMDelta:
    if isinstance(chunk, dict):
        return LLMDelta(
            tool_call=LLMToolCall(
                id=str(chunk.get("id") or ""),
                name=str(chunk.get("name") or ""),
                arguments=_parse_tool_arguments(chunk.get("arguments")),
            )
        )
    return LLMDelta(text=chunk)


def as_provider_error(exc: BaseException, what: str = "LLM") -> ProviderError:
    """Map an httpx transport failure to a typed provider error."""
    if isinstance(exc, ProviderError):
        return exc
    if isinstance(exc, httpx.TimeoutException):
        return ProviderTimeout(f"{what} timeout: {type(exc).__name__}")
    return ProviderUnavailable(f"{what} transport error: {type(exc).__name__}")
