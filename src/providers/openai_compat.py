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

Split layout (``parts/openai_compat``), loaded in this order by
``src/_source_parts.py``:

  settings   env reading, defaults, retry policy and OpenAICompatConfig
  wire       SSE parsing, request payloads, HTTP status mapping, timeouts
  deltas     stream chunk conversion and transport error mapping
  provider   OpenAICompatProvider: raw legacy stream and the async contract
  exports    ``__all__``

This module is a monkeypatch seam: callers and tests swap
``OpenAICompatProvider``, ``request_timeout`` and the HTTP clients on this
path. The parts are executed into this module's namespace, not imported as
submodules, so every call site, ``from ... import`` and ``dir()`` stay
unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/openai_compat",
    (
        "settings",
        "wire",
        "deltas",
        "provider",
        "exports",
    ),
)

del load_parts
