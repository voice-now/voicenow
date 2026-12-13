"""The adapter's ``__all__``.

Imported by ``src.providers.openai_compat``; see the package docstring of
``src.providers.parts.openai_compat``.
"""
from __future__ import annotations

from src.providers.parts.openai_compat.deltas import as_provider_error
from src.providers.parts.openai_compat.provider import OpenAICompatProvider
from src.providers.parts.openai_compat.settings import (
    DEFAULT_MODEL,
    OpenAICompatConfig,
    is_transient_llm_error,
)
from src.providers.parts.openai_compat.wire import raise_for_status

__all__ = [
    "DEFAULT_MODEL",
    "OpenAICompatConfig",
    "OpenAICompatProvider",
    "as_provider_error",
    "is_transient_llm_error",
    "raise_for_status",
]
