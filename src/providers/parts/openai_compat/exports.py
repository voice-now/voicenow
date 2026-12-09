"""The adapter's ``__all__``.

Part of ``src/providers/openai_compat.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from src.providers.openai_compat import (
    DEFAULT_MODEL,
    OpenAICompatConfig,
    OpenAICompatProvider,
    as_provider_error,
    is_transient_llm_error,
    raise_for_status,
)

__all__ = [
    "DEFAULT_MODEL",
    "OpenAICompatConfig",
    "OpenAICompatProvider",
    "as_provider_error",
    "is_transient_llm_error",
    "raise_for_status",
]
