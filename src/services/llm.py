"""Shim kompatibilitas LLM — logika transport pindah ke ``src/providers``.

Fase 0 Step 2 memindahkan I/O vendor ke :mod:`src.providers.openai_compat`.
Modul ini **mempertahankan permukaan impor lama** agar caller dan unit test
staging nol regresi:

* ``_llm_vendor``, ``_llm_token_stream``, ``strip_thinking``, ``stream_llm``,
  ``stream_sentences``, ``detect_emotion``, ``LLM_READ_TIMEOUT_S``,
  ``_LLM_MAX_TOKENS``.
* Patch point ``src.services._HTTPX`` tetap dipakai (diimpor lazy oleh adapter).
* Helper konsumen (emotion, thinking filter, sentence splitter) tetap tinggal
  di sini karena bukan I/O vendor.

Emotion heuristic dan format chunk legacy (``str``/``dict`` tool_call) sama
persis dengan implementasi sebelum Step 2.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from typing import Any, Literal

from src.providers.openai_compat import (
    OpenAICompatConfig,
    OpenAICompatProvider,
    is_transient_llm_error as _is_transient_llm_error,
)

# --- emotion heuristic ------------------------------------------------------

_SAD_KEYWORDS = re.compile(r"\b(maaf|mohon\s+maaf|disappoint|susah|gagal|gangguan)\b", re.IGNORECASE)
_HAPPY_KEYWORDS = re.compile(r"\b(wah|hore|selamat|bagus|syukur)\b|!", re.IGNORECASE)

EmotionLabel = Literal["sad", "happy", "neutral"]


def detect_emotion(text: str) -> EmotionLabel:
    """Heuristic emotion detection dari text patterns.

    Returns: "sad" | "happy" | "neutral"
    Priority: sad > happy > neutral (sad checked first — rare, distinctive).
    """
    if _SAD_KEYWORDS.search(text):
        return "sad"
    if _HAPPY_KEYWORDS.search(text):
        return "happy"
    return "neutral"


# --- LLM vendor + streaming (shim) ------------------------------------------


def _llm_vendor() -> tuple[str, str, str]:
    """Kembalikan (base_url, api_key, model) untuk Qwen text support.

    QWEN_* alias shim 1 release dipertahankan di ``OpenAICompatConfig.from_env``
    agar perilaku staging dan test lama identik.
    """
    config = OpenAICompatConfig.from_env()
    return config.base_url, config.api_key, config.model


# NR-03: batas jeda antar-chunk stream LLM. Dulu klien global 120 dtk + retry
# → satu giliran bisa macet ±4 menit, antrean brain penuh, giliran baru dibuang.
try:
    LLM_READ_TIMEOUT_S = float(os.environ.get("LLM_READ_TIMEOUT_S", "8"))
except ValueError:
    LLM_READ_TIMEOUT_S = 8.0


try:
    _LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "240"))
except ValueError:
    _LLM_MAX_TOKENS = 240


def _llm_token_stream(
    messages: list[dict[str, Any]],
    response_format: dict[str, Any] | None = None,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | dict[str, Any] | None = None,
) -> Iterator[str | dict[str, Any]]:
    """Raw SSE token stream dari adapter OpenAI-compatible.

    Yield ``str`` untuk token teks biasa atau ``dict {"type":"tool_call",...}``
    untuk tool call. Retry transient dan format chunk identik perilaku lama.
    """
    adapter = OpenAICompatProvider()
    yield from adapter.stream_raw(
        messages,
        response_format=response_format,
        tools=tools,
        tool_choice=tool_choice,
        read_timeout_s=LLM_READ_TIMEOUT_S,
        max_tokens=_LLM_MAX_TOKENS,
    )


def strip_thinking(stream: Iterator[str | dict[str, Any]]) -> Iterator[str | dict[str, Any]]:
    """Drop <think>...</think> block (MiniMax) atau passthrough (Qwen).

    T-24: Qwen tidak pernah mengirim <think> inline. Kalau kita menunggu
    </think> sampai akhir stream, agent bisu total. Solusi: cek 40 karakter
    pertama — kalau tidak ada '<think', passthrough dari chunk pertama.
    T-LAT-03: dict chunks (tool_call) pass-through apa adanya.
    ponytail: bugfix — sebelumnya kalau stream berakhir dengan len(head)<40
    (jawaban pendek), Fase 2 iterates the exhausted generator → 0 output.
    Fix: yield head kalau loop selesai natural tanpa break.
    """
    head = ""
    for chunk in stream:
        if isinstance(chunk, dict):
            yield chunk
            continue
        head += chunk
        if "<think" in head[:40]:
            buf = head
            yield from _drop_think(stream, buf)
            return
        if len(head) >= 40:
            yield head
            yield from stream
            return
    if head:
        yield head


def _drop_think(stream: Iterator[str | dict[str, Any]], buf: str) -> Iterator[str | dict[str, Any]]:
    """Buang chars sampai </think>, lalu yield sisanya (perilaku T-23)."""
    if "</think>" in buf:
        tail = buf.split("</think>", 1)[1]
        if tail:
            yield tail
        yield from stream
        return
    current = buf
    for chunk in stream:
        if isinstance(chunk, dict):
            yield chunk
            continue
        current += chunk
        if "</think>" in current:
            tail = current.split("</think>", 1)[1]
            if tail:
                yield tail
            yield from stream
            return


def stream_llm(
    messages: list[dict[str, Any]],
    response_format: dict[str, Any] | None = None,
    tools: list[dict[str, Any]] | None = None,
    tool_choice: str | dict[str, Any] | None = None,
) -> Iterator[str | dict[str, Any]]:
    """Stream LLM response text with <think> blocks stripped.

    `response_format` (optional): OpenAI-compatible dict, e.g.
    `{"type": "json_object"}` to force JSON output (Qwen supports this).
    T-LAT-03: `tools`/`tool_choice` (OpenAI-compatible). Yield `str` untuk
    token teks biasa atau `dict {"type":"tool_call",...}` untuk tool call.
    """
    stream = _llm_token_stream(
        messages,
        response_format=response_format,
        tools=tools,
        tool_choice=tool_choice,
    )
    # FASE-1.1: hanya MiniMax yang menyisipkan <think>…</think> inline. Qwen
    # tidak pernah (T-24), dan payload kita mengirim `enable_thinking: False`.
    # Untuk Qwen, strip_thinking menahan 40 karakter pertama tanpa guna —
    # terukur +100…190 ms sebelum TTS boleh menyala (docs/07 §10.6 no. 6).
    # Jalur MiniMax TIDAK berubah (fallback vendor tetap difilter).
    return stream


# T-LAT-08: pecah token LLM stream jadi kalimat untuk TTS per-kalimat.
_SENT_END = re.compile(r"[.!?]\s")


def stream_sentences(token_iter: Iterator[str | dict[str, Any]]) -> Iterator[str | dict[str, Any]]:
    """T-LAT-08: pecah token LLM stream jadi kalimat.

    Yield tiap kalimat saat regex ``[.!?]\\s`` matched. Kalimat terakhir
    (tanpa terminator) di-flush saat iterator habis. Dict chunks
    (tool_call) di-pass-through immediately setelah discard partial buffer.
    """
    buf = ""
    for tok in token_iter:
        if isinstance(tok, dict):
            buf = ""
            yield tok
            continue
        buf += tok
        while True:
            m = _SENT_END.search(buf)
            if not m:
                break
            end = m.end()
            sentence = buf[:end].strip()
            buf = buf[end:]
            if sentence:
                yield sentence
    tail = buf.strip()
    if tail:
        yield tail


__all__ = [
    "EmotionLabel",
    "LLM_READ_TIMEOUT_S",
    "_HAPPY_KEYWORDS",
    "_LLM_MAX_TOKENS",
    "_SAD_KEYWORDS",
    "_SENT_END",
    "_drop_think",
    "_is_transient_llm_error",
    "_llm_token_stream",
    "_llm_vendor",
    "detect_emotion",
    "stream_llm",
    "stream_sentences",
    "strip_thinking",
]
