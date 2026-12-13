"""The OpenAI-compatible adapter: legacy raw stream and the async LLMProvider contract.

Imported by ``src.providers.openai_compat``; see the package docstring of
``src.providers.parts.openai_compat``.
"""
from __future__ import annotations

import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from typing import Any

import httpx

from src.providers.base import ProviderError, ProviderTimeout, ProviderUnavailable, Usage
from src.providers.llm import (
    LLMDelta,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMToolCall,
)

import src.providers.openai_compat as _facade  # late-bound patch seam
from src.providers.parts.openai_compat.deltas import _delta_of, as_provider_error
from src.providers.parts.openai_compat.settings import (
    OpenAICompatConfig,
    is_transient_llm_error,
)
from src.providers.parts.openai_compat.wire import (
    _message_payload,
    _parse_sse_line,
    _parse_tool_arguments,
    _tool_payload,
    raise_for_status,
)


class OpenAICompatProvider(LLMProvider):
    """Adapter standar OpenAI-compatible. ``name`` = ``openai_compat``."""

    name = "openai_compat"

    def __init__(
        self,
        config: OpenAICompatConfig | None = None,
        *,
        http_client: httpx.Client | None = None,
        async_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._sync_client = http_client
        self._async_client = async_client
        self._owns_async_client = async_client is None

    # -- klien ------------------------------------------------------------

    def config(self) -> OpenAICompatConfig:
        """Konfigurasi efektif; tanpa override dibaca dari env setiap panggilan."""
        return self._config or OpenAICompatConfig.from_env()

    def with_model(self, model: str) -> OpenAICompatProvider:
        """Copy of this adapter with another model (shared injected clients)."""
        return OpenAICompatProvider(
            replace(self.config(), model=model),
            http_client=self._sync_client,
            async_client=None if self._owns_async_client else self._async_client,
        )

    def _sync_http(self) -> httpx.Client:
        if self._sync_client is not None:
            return self._sync_client
        # Legacy patch point: callers/tests may swap ``src.services._HTTPX``.
        from src.services import _HTTPX

        return _HTTPX

    def _async_http(self) -> httpx.AsyncClient:
        if self._async_client is None:
            self._async_client = httpx.AsyncClient()
        return self._async_client

    # -- jalur legacy (sync raw chunks) -----------------------------------

    def stream_raw(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        read_timeout_s: float | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> Iterator[str | dict[str, Any]]:
        """Stream SSE mentah format lama: ``str`` token atau dict tool_call.

        Retry SEKALI pada error transport transient hanya sebelum token pertama.
        """
        cfg = self.config()
        read_timeout = cfg.read_timeout_s if read_timeout_s is None else read_timeout_s
        budget = cfg.max_tokens if max_tokens is None else max_tokens
        temp = cfg.temperature if temperature is None else temperature
        payload: dict[str, Any] = {
            "model": cfg.model,
            # NR-08: plafon pengaman monolog (jawaban suara ±20 kata ≈ 40 token; tool
            # args & JSON slot < 150). Panjang sebenarnya diatur prompt, bukan ini.
            "max_tokens": budget,
            "stream": True,
            "temperature": temp,
            "enable_thinking": False,
            "messages": messages,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        # MKT-01: list kosong = tanpa tool — API menolak `tools: []` (dan
        # `tool_choice` tanpa tools), jadi keduanya di-omit untuk tools kosong.
        if tools:
            payload["tools"] = tools
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice

        def _once() -> Iterator[str | dict[str, Any]]:
            timeout = httpx.Timeout(10.0, connect=cfg.connect_timeout_s, read=read_timeout)
            with self._sync_http().stream(
                "POST", cfg.chat_url(), headers=cfg.headers(), json=payload, timeout=timeout
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    done, chunks = _parse_sse_line(line, model=cfg.model, has_tools=bool(tools))
                    if done:
                        return
                    yield from chunks

        yielded_any = False
        try:
            for item in _once():
                yielded_any = True
                yield item
            return
        except Exception as exc:
            if yielded_any or not is_transient_llm_error(exc):
                raise
            print(f"[llm] transient ({exc}) — retry 1x koneksi fresh", file=sys.stderr)
        yield from _once()

    # -- kontrak LLMProvider ----------------------------------------------

    def _payload_for(self, req: LLMRequest, cfg: OpenAICompatConfig, *, stream: bool) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": req.model or cfg.model,
            "max_tokens": req.max_tokens,
            "stream": stream,
            "temperature": req.temperature,
            "messages": [_message_payload(message) for message in req.messages],
        }
        if req.response_format == "json":
            payload["response_format"] = {"type": "json_object"}
        if req.tools:
            payload["tools"] = [_tool_payload(tool) for tool in req.tools]
            payload["tool_choice"] = req.tool_choice
        if req.stop:
            payload["stop"] = list(req.stop)
        if cfg.extra_payload:
            payload.update(dict(cfg.extra_payload))
        return payload

    async def complete(self, req: LLMRequest) -> LLMResponse:
        cfg = self.config()
        payload = self._payload_for(req, cfg, stream=False)
        timeout, timeout_s = _facade.request_timeout(req, cfg)
        try:
            resp = await self._async_http().post(
                cfg.chat_url(), headers=cfg.headers(), json=payload, timeout=timeout
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout(f"LLM timeout setelah {timeout_s:g} dtk") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"LLM transport error: {type(exc).__name__}") from exc

        raise_for_status(resp)
        try:
            data = resp.json()
        except ValueError as exc:
            raise ProviderError("LLM response bukan JSON") from exc

        choices = data.get("choices") or []
        message = (choices[0].get("message") or {}) if choices else {}
        tool_calls = [
            LLMToolCall(
                id=str(row.get("id") or ""),
                name=str((row.get("function") or {}).get("name") or ""),
                arguments=_parse_tool_arguments((row.get("function") or {}).get("arguments")),
            )
            for row in (message.get("tool_calls") or [])
        ]
        usage_row = data.get("usage") or {}
        return LLMResponse(
            text=str(message.get("content") or ""),
            tool_calls=tool_calls,
            finish_reason=str((choices[0].get("finish_reason") if choices else None) or "stop"),
            usage=Usage(
                input_tokens=int(usage_row.get("prompt_tokens") or 0),
                output_tokens=int(usage_row.get("completion_tokens") or 0),
            ),
            provider=self.name,
            model=str(data.get("model") or payload["model"]),
        )

    async def stream(self, req: LLMRequest) -> AsyncIterator[LLMDelta]:
        """Stream ``LLMDelta`` di atas transport async.

        Catatan: chunk tool_call legacy bisa berisi argumen JSON parsial;
        ``arguments`` baru diisi bila potongan itu sudah JSON utuh.
        """
        cfg = self.config()
        payload = self._payload_for(req, cfg, stream=True)
        timeout, _timeout_s = _facade.request_timeout(req, cfg)

        yielded_any = False
        for attempt in (0, 1):
            try:
                async for delta in self._stream_once(cfg, payload, timeout):
                    yielded_any = True
                    yield delta
                return
            except Exception as exc:
                if yielded_any or attempt == 1 or not is_transient_llm_error(exc):
                    if isinstance(exc, ProviderError):
                        raise
                    raise as_provider_error(exc) from exc
                print(f"[llm] transient ({exc}) — retry 1x koneksi fresh", file=sys.stderr)

    async def _stream_once(
        self, cfg: OpenAICompatConfig, payload: dict[str, Any], timeout: httpx.Timeout
    ) -> AsyncIterator[LLMDelta]:
        async with self._async_http().stream(
            "POST", cfg.chat_url(), headers=cfg.headers(), json=payload, timeout=timeout
        ) as resp:
            raise_for_status(resp)
            async for line in resp.aiter_lines():
                done, chunks = _parse_sse_line(line, model=cfg.model, has_tools=bool(payload.get("tools")))
                if done:
                    return
                for chunk in chunks:
                    yield _delta_of(chunk)

    def capabilities(self) -> dict[str, bool]:
        return {
            "streaming": True,
            "tools": True,
            "json_mode": True,
            "vision": False,
            "reasoning": False,
        }

    async def close(self) -> None:
        if self._async_client is not None and self._owns_async_client:
            await self._async_client.aclose()
            self._async_client = None

