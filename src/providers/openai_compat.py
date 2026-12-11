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
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import httpx

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    Usage,
)
from src.providers.llm import (
    LLMDelta,
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    LLMToolCall,
    LLMToolSpec,
)

DEFAULT_MODEL = "qwen3.8-flash"
"""AIH-MODEL-20261115: default teks (AI Inbox) saat ``LLM_MODEL`` kosong."""

# FIX-02: error transport transient (stale keep-alive pool T-LAT-01 yang ditutup
# vendor saat idle → Errno 54 / RemoteProtocolError pada POST pertama) layak
# retry SEKALI. Hanya sebelum token pertama keluar — sesudahnya retry akan
# menduplikasi ucapan/TTS. Error HTTP (4xx/5xx) bukan transient: tanpa retry.
_TRANSIENT_ERRNOS = frozenset({54, 104, 110})  # reset by peer / by peer / timed out


def _env_float(source: Mapping[str, str], name: str, default: float) -> float:
    try:
        return float(source.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_int(source: Mapping[str, str], name: str, default: int) -> int:
    try:
        return int(source.get(name, default))
    except (TypeError, ValueError):
        return default


def is_transient_llm_error(exc: BaseException) -> bool:
    """Transient transport error yang aman di-retry sebelum token pertama."""
    if isinstance(exc, httpx.ReadTimeout):
        return False  # NR-03: vendor lambat ≠ koneksi basi — retry hanya menggandakan hening
    if isinstance(exc, (httpx.RemoteProtocolError, httpx.ConnectError, httpx.TimeoutException)):
        return True
    if isinstance(exc, OSError) and exc.errno in _TRANSIENT_ERRNOS:
        return True
    return False


@dataclass(frozen=True, slots=True)
class OpenAICompatConfig:
    """Konfigurasi adapter. Dibaca dari env pada setiap panggilan legacy."""

    base_url: str
    api_key: str
    model: str = DEFAULT_MODEL
    temperature: float = 0.6
    max_tokens: int = 240
    read_timeout_s: float = 8.0
    connect_timeout_s: float = 5.0
    request_timeout_s: float = 10.0
    extra_payload: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> OpenAICompatConfig:
        """Bangun konfigurasi dari env; alias ``QWEN_*`` = shim 1 rilis.

        ``environ`` boleh diinjek (registry/test); default ``os.environ``.
        Melempar :class:`ProviderNotConfigured` (subclass ``RuntimeError``)
        dengan pesan yang sama seperti ``_llm_vendor()`` lama.
        """
        source = os.environ if environ is None else environ
        base_url = (source.get("LLM_BASE_URL") or source.get("QWEN_BASE_URL") or "").rstrip("/")
        api_key = source.get("LLM_API_KEY") or source.get("QWEN_API_KEY") or ""
        model = source.get("LLM_MODEL") or source.get("QWEN_MODEL") or ""
        if not (base_url and api_key):
            raise ProviderNotConfigured(
                "LLM_BASE_URL and LLM_API_KEY required for Qwen text support"
            )
        return cls(
            base_url=base_url,
            api_key=api_key,
            model=model or DEFAULT_MODEL,
            temperature=_env_float(source, "LLM_TEMPERATURE", 0.6),
            max_tokens=_env_int(source, "LLM_MAX_TOKENS", 240),
            read_timeout_s=_env_float(source, "LLM_READ_TIMEOUT_S", 8.0),
        )

    def chat_url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }


def _parse_sse_line(
    line: str, *, model: str, has_tools: bool
) -> tuple[bool, list[str | dict[str, Any]]]:
    """Urai satu baris SSE. ``(done, chunks)``; bentuk chunk legacy dipertahankan."""
    if not line or not line.startswith("data:"):
        return False, []
    payload_str = line[len("data:") :].strip()
    if payload_str == "[DONE]":
        return True, []
    try:
        obj = json.loads(payload_str)
    except json.JSONDecodeError:
        return False, []
    # STP-01: qwen3.6-flash (Token Plan) mengirim chunk SSE dengan
    # "choices": [] (mis. chunk usage akhir) — default [{}] dari
    # .get() tidak berlaku karena key ADA dengan list kosong.
    choices = obj.get("choices") or []
    delta = choices[0].get("delta", {}) if choices else {}
    # NR-01: finish_reason selain stop = sebab giliran kosong/terpotong
    # (insiden 6 Okt: tool_calls tanpa teks) — dulu tak pernah dibaca.
    finish_reason = choices[0].get("finish_reason") if choices else None
    if finish_reason and finish_reason != "stop":
        print(f"[llm] finish={finish_reason} model={model} tools={has_tools}", file=sys.stderr)
    tool_calls_delta = delta.get("tool_calls")
    if tool_calls_delta:
        return False, [
            {
                "type": "tool_call",
                "index": tc.get("index"),
                "id": tc.get("id"),
                "name": tc.get("function", {}).get("name"),
                "arguments": tc.get("function", {}).get("arguments", ""),
            }
            for tc in tool_calls_delta
        ]
    chunk = delta.get("content")
    # ponytail: Qwen mengirim content=null selama reasoning_content aktif.
    if chunk:
        return False, [chunk]
    return False, []


def _message_payload(message: LLMMessage) -> dict[str, Any]:
    row: dict[str, Any] = {"role": message.role}
    if message.content is not None:
        row["content"] = message.content
    if message.name:
        row["name"] = message.name
    if message.tool_call_id:
        row["tool_call_id"] = message.tool_call_id
    if message.tool_calls:
        row["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, ensure_ascii=False),
                },
            }
            for call in message.tool_calls
        ]
    return row


def _tool_payload(tool: LLMToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def _parse_tool_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _retry_after_s(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("retry-after", ""))
    except (TypeError, ValueError):
        return None


def raise_for_status(resp: httpx.Response, what: str = "LLM") -> None:
    """Map a vendor HTTP status onto the typed provider errors.

    Shared by every HTTP adapter so 401/403, 429, timeouts and 5xx behave the
    same everywhere. Response bodies are never included, so credentials and
    vendor payloads cannot leak through messages.
    """
    code = resp.status_code
    if code < 400:
        return
    if code in (401, 403):
        raise ProviderAuthError(f"{what} rejected (HTTP {code})")
    if code == 429:
        raise ProviderRateLimited(f"{what} rate limited (HTTP 429)", retry_after_s=_retry_after_s(resp))
    if code in (408, 504):
        raise ProviderTimeout(f"{what} timeout (HTTP {code})")
    if code >= 500:
        raise ProviderUnavailable(f"{what} upstream HTTP {code}")
    raise ProviderError(f"{what} upstream HTTP {code}")


def request_timeout(req: LLMRequest, cfg: OpenAICompatConfig) -> tuple[httpx.Timeout, float]:
    """Effective timeout for one request: explicit override, else the adapter's.

    ``LLMRequest.timeout_s=None`` means "use the configured read budget"
    (``LLM_READ_TIMEOUT_S``). Without this, every ``complete()`` call used the
    old 8 s request default and a local model that needs 25-30 s to load timed
    out even when the operator raised the env value.
    """
    total = cfg.read_timeout_s if req.timeout_s is None else float(req.timeout_s)
    return httpx.Timeout(max(total, 0.1), connect=cfg.connect_timeout_s), total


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
        timeout, timeout_s = request_timeout(req, cfg)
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
        timeout, _timeout_s = request_timeout(req, cfg)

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


__all__ = [
    "DEFAULT_MODEL",
    "OpenAICompatConfig",
    "OpenAICompatProvider",
    "as_provider_error",
    "is_transient_llm_error",
    "raise_for_status",
]
