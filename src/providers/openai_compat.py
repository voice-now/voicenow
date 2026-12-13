"""Adapter LLM OpenAI-compatible (Qwen/DashScope, OpenAI, Ollama, vLLM, DeepSeek).

Logika transport dipindahkan dari ``src/services/llm.py`` pada Fase 0 Step 2.
Dua jalur hidup berdampingan:

* :meth:`OpenAICompatProvider.stream_raw` — jalur legacy yang dipakai shim
  ``src/services/llm.py``. Payload, retry transient, dan bentuk chunk
  (``str`` / ``dict {"type": "tool_call", ...}``) dipertahankan persis agar
  caller dan test lama nol regresi.
* :meth:`OpenAICompatProvider.complete` / :meth:`stream` — kontrak
  :class:`~src.providers.llm.LLMProvider` (async, chunk ``LLMDelta``).

Kredensial dibaca dari env setiap panggilan (``LLM_BASE_URL``/``LLM_API_KEY``,
alias ``QWEN_*`` dipertahankan satu rilis seperti perilaku lama). Tidak ada
rahasia yang masuk log.

Split layout (``parts/openai_compat``), imported in this order:

  settings   env reading, defaults, retry policy and OpenAICompatConfig
  wire       SSE parsing, request payloads, HTTP status mapping, timeouts
  deltas     stream chunk conversion and transport error mapping
  provider   OpenAICompatProvider: raw legacy stream and the async contract
  exports    ``__all__``

This module is a monkeypatch seam: callers and tests swap
``OpenAICompatProvider``, ``request_timeout`` and the HTTP clients on this
path. The parts are ordinary modules; this module imports them in order and
re-exports every name. A call site that must honour a patch made here reads the
name from this module at call time
(``import src.providers.openai_compat as _facade``), which keeps the seams
working while the code itself lives in a real module.
"""

from __future__ import annotations

import json  # noqa: F401 - re-exported namespace
import os  # noqa: F401 - re-exported namespace
import sys  # noqa: F401 - re-exported namespace
from collections.abc import AsyncIterator, Iterator, Mapping  # noqa: F401
from dataclasses import dataclass, field, replace  # noqa: F401 - re-exported namespace
from typing import Any  # noqa: F401 - re-exported namespace

import httpx  # noqa: F401 - re-exported namespace

from src.providers.base import (  # noqa: F401 - re-exported namespace
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    Usage,
)
from src.providers.llm import (  # noqa: F401 - re-exported namespace
    LLMDelta,
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMToolCall,
    LLMToolSpec,
)

# One responsibility per module; every name below is re-exported unchanged.
from src.providers.parts.openai_compat.settings import (  # noqa: F401 - re-exported namespace
    DEFAULT_MODEL,
    _TRANSIENT_ERRNOS,
    _env_float,
    _env_int,
    is_transient_llm_error,
    OpenAICompatConfig,
)
from src.providers.parts.openai_compat.wire import (  # noqa: F401 - re-exported namespace
    _message_payload,
    _parse_sse_line,
    _parse_tool_arguments,
    _retry_after_s,
    _tool_payload,
    raise_for_status,
    request_timeout,
)
from src.providers.parts.openai_compat.deltas import (  # noqa: F401 - re-exported namespace
    _delta_of,
    as_provider_error,
)
from src.providers.parts.openai_compat.provider import OpenAICompatProvider  # noqa: F401
from src.providers.parts.openai_compat.exports import __all__ as __all__
