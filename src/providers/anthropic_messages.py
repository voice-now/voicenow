"""Native Anthropic Messages adapter for the internal ``LLMProvider`` contract.

This speaks the Anthropic Messages wire format directly; it is not an alias or a
proxy over the OpenAI Chat Completions adapter. The differences that make that
necessary are real protocol differences:

* ``POST /v1/messages`` with ``x-api-key`` and the required
  ``anthropic-version`` header (never ``Authorization: Bearer``);
* a top-level ``system`` parameter instead of a system message;
* ``tools[].input_schema`` and ``tool_use`` / ``tool_result`` content blocks
  instead of OpenAI function tools;
* named SSE events (``message_start``, ``content_block_delta``, ...) instead of
  ``data:`` chunks terminated by ``[DONE]``.

The header version is pinned to ``2026-10-21``, the current version listed in
the Claude API versioning reference at the time of writing. That version
removed ``temperature``, ``top_p`` and ``top_k``; sending any of them is a 400,
so this adapter never sends them. A version override is read from
``ANTHROPIC_VERSION`` and must be a ``YYYY-MM-DD`` value.

Sources verified for this slice:

* https://platform.claude.com/docs/en/api/versioning
* https://platform.claude.com/docs/en/api/messages/create
* https://platform.claude.com/docs/en/build-with-claude/streaming
* https://platform.claude.com/docs/en/api/errors
* https://platform.claude.com/docs/en/api/models/list

The adapter is opt-in: the registry default remains ``openai_compat``. Select it
with ``LLM_PROVIDER=anthropic_messages`` and the existing ``LLM_BASE_URL`` /
``LLM_API_KEY`` / ``LLM_MODEL`` variables. There is no default model id; the
operator must supply one (the adapter never invents or guesses a model).

Security boundaries:

* HTTPS is required for cloud endpoints; plain HTTP is accepted only for a
  bounded loopback fixture/operator endpoint (``localhost``, ``127.0.0.0/8``,
  ``::1``).
* The base URL may have no userinfo, query, fragment or arbitrary path; only an
  empty path or ``/v1`` is accepted.
* Redirects are refused; request/response bytes are capped; errors never include
  the upstream body, request body, key, URL, headers or exception chain.
* ``response_format="json"`` is not representable on this protocol and raises
  ``ProviderUnsupported`` instead of being silently ignored.

Implementation is split under ``src/providers/parts/anthropic_messages/`` and
composed here with ordinary package imports. The public module path is
unchanged: ``settings`` owns env/config validation, ``wire`` the Messages
payload/SSE format and status mapping, ``provider`` the adapter, and ``exports``
the declared ``__all__``. Every name is re-exported here, and ``_new_client``
stays late-bound through this module so a monkeypatch here is honoured.
"""

from __future__ import annotations

import httpx  # noqa: F401 - re-exported namespace
from collections.abc import AsyncIterator, Mapping, Sequence  # noqa: F401
from typing import Any  # noqa: F401 - re-exported namespace

from src.providers.base import (  # noqa: F401 - re-exported namespace
    ProviderAuthError,
    ProviderError,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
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
from src.providers.parts.anthropic_messages.settings import (  # noqa: F401
    ADAPTER_NAME,
    DEFAULT_API_VERSION,
    DEFAULT_CONNECT_TIMEOUT_S,
    DEFAULT_READ_TIMEOUT_S,
    MAX_BODY_BYTES,
    MAX_TIMEOUT_S,
    AnthropicMessagesConfig,
    _bounded_timeout,
    _clean,
    _env_float,
    _is_bounded_loopback,
    _is_unsafe_ip,
    _validate_base_url,
)
from src.providers.parts.anthropic_messages.wire import (  # noqa: F401
    _bounded_lines,
    _decode_line,
    _delta_finish_reason,
    _event_index,
    _finish_reason,
    _int,
    _map_messages,
    _parse_tool_input,
    _payload,
    _raise_for_status,
    _read_limited,
    _read_timeout,
    _response_from_message,
    _retry_after,
    _sse_payload,
    _stream_error,
    _tool_choice,
    _usage,
)
from src.providers.parts.anthropic_messages.provider import (  # noqa: F401
    AnthropicMessagesProvider,
    _new_client,
)
from src.providers.parts.anthropic_messages.exports import __all__ as __all__
