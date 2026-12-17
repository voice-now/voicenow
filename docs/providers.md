# Providers

Voice Now is model-agnostic. Every AI vendor call goes through
`src/providers/`, which defines small, neutral protocols and a registry that
binds concrete adapters at runtime. The rest of the core (agents, inbox, voice
pipeline, Meta handlers) only sees neutral types — a provider can be swapped
with an environment variable, and a missing provider degrades in a typed way
instead of returning a 500.

This guide covers:

- [Design rules](#design-rules)
- [The four provider kinds](#the-four-provider-kinds)
- [Typed errors](#typed-errors)
- [Shared value types](#shared-value-types)
- [LLMProvider](#llmprovider)
- [STTProvider](#sttprovider)
- [TTSProvider](#ttsprovider)
- [RealtimeVoiceProvider](#realtimevoiceprovider)
- [ProviderRegistry](#providerregistry)
- [Selecting an adapter](#selecting-an-adapter)
- [Writing a custom adapter](#writing-a-custom-adapter)
- [Testing adapters](#testing-adapters)
- [Checklist](#checklist)

## Design rules

1. **One seam for model calls.** `src/providers/` is where LLM, STT, TTS and
   realtime adapters import vendor SDKs or speak vendor wire formats; core turn
   modules import the protocols, never an adapter implementation. Documented
   exceptions outside the turn path: optional RAG embeddings lazily import the
   `openai` SDK from the optional `rag` extra
   (`src/storage/parts/rag_ingest/config.py`), and flow checkpoints use
   `langgraph` / `langchain_core` (`src/flow/graph/checkpoints.py`).
2. **Typed degradation.** Unconfigured providers raise
   `ProviderNotConfigured`; callers use `resolve_or_none()` (or the helper
   `src.meta_voice.registry_replier`) and take a documented fallback. For
   example, an inbound WhatsApp voice note with no STT configured is forwarded
   to the Human Inbox (`unsupported_media`) instead of being translated into a
   made-up transcript; a failed STT call also hands off (`ai_stt_failed`), and
   a missing/failed TTS falls back to a text reply.
3. **No secrets in logs or responses.** Adapters never log API keys, full vendor
   error bodies, or audio bytes. The status endpoint reports capability names
   only.
4. **Capabilities are explicit.** Every adapter reports
   `capabilities() -> dict[str, bool]` so the UI and the agent runtime can avoid
   asking for a feature the provider does not have.
5. **Local-first is a first-class path.** The bundled adapters target
   OpenAI-compatible HTTP endpoints, which covers OpenAI, vLLM, Ollama,
   faster-whisper and Kokoro without wheel-heavy ML dependencies in the core
   image.

## The four provider kinds

| Kind | Protocol | Typical job | Bundled default |
| --- | --- | --- | --- |
| `llm` | `LLMProvider` | Chat completion, tools, JSON mode, streaming | OpenAI-compatible HTTP (`LLM_BASE_URL`) |
| `stt` | `STTProvider` | Speech-to-text for inbound voice notes | faster-whisper server (`STT_BASE_URL`) |
| `tts` | `TTSProvider` | Text-to-speech voice notes | Kokoro-FastAPI / Piper-HTTP (`TTS_BASE_URL`) |
| `realtime` | `RealtimeVoiceProvider` | Full-duplex live calls (v1.1) | None unless selected: `REALTIME_PROVIDER=qwen_realtime` or bind your own |

## Typed errors

Import from `src.providers.base`. They all derive from `ProviderError`
(a `RuntimeError`), so a single `except ProviderError` is a safe boundary.

| Error | Meaning | Retry? |
| --- | --- | --- |
| `ProviderNotConfigured` | Missing endpoint or credentials. Callers must degrade, never 500 | No, after configuration |
| `ProviderTimeout` | Deadline exceeded. Only retry when no partial output was produced | Usually |
| `ProviderRateLimited` | Vendor returned 429. Carries `retry_after_s` when known | Yes, after the delay |
| `ProviderAuthError` | 401/403 — bad key, wrong endpoint or revoked access | No |
| `ProviderUnavailable` | 5xx or network failure; vendor temporarily unreachable | Later |
| `ProviderUnsupported` | Adapter does not implement the requested capability | No |

## Shared value types

```python
from src.providers.base import AudioClip, AgentReply, Usage

Usage(input_tokens=0, output_tokens=0, audio_seconds=0.0, characters=0)
AudioClip(data=b"...", mime="audio/ogg; codecs=opus", sample_rate=16000, duration_s=1.2)
AgentReply(ok=True, text="Halo", conversation_id="...", reason="ok")
```

- `AudioClip.mime` is always explicit. Local adapters set `usage` to zeroes
  rather than inventing prices.
- `AgentReply.audio` is a raw `AudioClip` and is deliberately excluded from
  `to_payload()` — JSON responses never carry bytes.

## LLMProvider

```python
from collections.abc import AsyncIterator

from src.providers.llm import (
    LLMDelta, LLMMessage, LLMProvider, LLMRequest, LLMResponse,
    LLMToolCall, LLMToolSpec,
)


class MyLLM:
    name = "my-llm"

    async def complete(self, req: LLMRequest) -> LLMResponse: ...
    def stream(self, req: LLMRequest) -> AsyncIterator[LLMDelta]: ...
    def capabilities(self) -> dict[str, bool]: ...
    async def close(self) -> None: ...
```

Request fields (`LLMRequest`):

| Field | Default | Notes |
| --- | --- | --- |
| `messages` | required | `system` / `user` / `assistant` / `tool` roles |
| `model` | `None` | `None` means the adapter's configured default |
| `temperature` | `0.3` | |
| `max_tokens` | `256` | |
| `tools` | `()` | `LLMToolSpec` list (OpenAI function-tool subset) |
| `tool_choice` | `"auto"` | `auto` / `none` / `required` |
| `response_format` | `"text"` | `text` / `json` |
| `timeout_s` | `None` | `None` = the adapter's `LLM_READ_TIMEOUT_S` (8 s); an explicit value overrides it |
| `stop` | `()` | Stop sequences |

`complete()` must not return partial text after a failure. `stream()` yields
`LLMDelta` chunks (text or a single tool call, never both) and **must** close its
generator promptly on cancellation — barge-in depends on it. `capabilities()`
uses these keys: `streaming`, `tools`, `json_mode`, `vision`, `reasoning`.

### Bundled OpenAI-compatible adapter

`src/providers/openai_compat.py` speaks `POST {base_url}/chat/completions`, so it
works with OpenAI, DashScope/Qwen, DeepSeek, vLLM and Ollama.

| Variable | Required | Default |
| --- | --- | --- |
| `LLM_BASE_URL` | yes | — (`QWEN_BASE_URL` alias) |
| `LLM_API_KEY` | yes | — (`QWEN_API_KEY` alias) |
| `LLM_MODEL` | no | `qwen3.8-flash` |
| `LLM_TEMPERATURE` | no | `0.6` |
| `LLM_MAX_TOKENS` | no | `240` |
| `LLM_READ_TIMEOUT_S` | no | `8` |

`docker-compose.yml` sets `LLM_READ_TIMEOUT_S=120` for the offline profile: a
CPU-only Ollama can take 25-30 s to load the model on the first turn. A provider
timeout is reported as the typed, retryable `llm_timeout` (an unreachable
endpoint as `llm_unavailable`), so the caller can retry the same message instead
of treating the conversation as dead. Hosted providers that stream promptly can
lower the value back to `8`.

Transient transport failures (connection reset, remote protocol error, connect
timeout) are retried **once**, before the first token. HTTP 4xx/5xx are never
retried and map to the typed errors above. A reasoning model's `</think>` block
is filtered from user-visible text by the consumer in `src/services/llm.py`.

## STTProvider

```python
from src.providers.stt import STTProvider, STTRequest, Transcript, TranscriptSegment
```

| Field (`STTRequest`) | Default | Notes |
| --- | --- | --- |
| `audio` | required | `AudioClip` with raw bytes and MIME |
| `language` | `None` | `None` = auto-detect |
| `prompt` | `""` | Vocabulary bias (business names, menu items) |
| `diarize` | `False` | Speaker labels |
| `timeout_s` | `30.0` | |

`transcribe()` returns `Transcript(text, language, segments, is_partial, usage,
provider)`. `stream()` yields partial `TranscriptSegment`s for streaming modes
(v1.1). Capability keys: `streaming`, `diarization`, `language_detect`,
`word_timestamps`.

### Bundled local adapter

`src/providers/local_whisper.py` posts multipart audio to
`{STT_BASE_URL}/audio/transcriptions` (the `/v1` suffix is appended once, never
doubled). It is compatible with `fedirz/faster-whisper-server` and
`speaches`.

| Variable | Required | Notes |
| --- | --- | --- |
| `STT_BASE_URL` | yes | Empty = `ProviderNotConfigured` |
| `STT_API_KEY` | no | Sent as Bearer only when set |
| `STT_MODEL` | no | Default `whisper-1` |
| `STT_TIMEOUT_S` | no | Default `30` |

## TTSProvider

```python
from src.providers.tts import TTSProvider, TTSRequest, TTSResult, VoiceSpec
```

`TTSRequest(text, voice, format, sample_rate, timeout_s)`; `TTSFormat` is one of
`opus`, `mp3`, `wav`, `pcm`. `voices()` returns the catalog (`VoiceSpec(id,
language, style, speed, ref_text, ref_audio)`), and `capabilities()` uses
`streaming`, `cloning`, `styles`, `multilingual`, `ssml`.

### Bundled local adapter

`src/providers/local_kokoro.py` posts to `{TTS_BASE_URL}/audio/speech`
(OpenAI-compatible). It maps output formats to MIME types
(`opus` → `audio/ogg`, `mp3` → `audio/mpeg`, `wav` → `audio/wav`,
`pcm` → `audio/pcm`).

| Variable | Required | Default |
| --- | --- | --- |
| `TTS_BASE_URL` | yes | — |
| `TTS_API_KEY` | no | — |
| `TTS_MODEL` | no | `kokoro` |
| `TTS_VOICE` | no | `af_heart` |
| `TTS_FORMAT` | no | `opus` |
| `TTS_TIMEOUT_S` | no | `30` |

### Bundled Qwen Audio adapter

`src/providers/qwen_tts.py` speaks DashScope's `SpeechSynthesizer` over both
HTTP (`POST {base}/api/v1/services/audio/tts/SpeechSynthesizer`) and WebSocket
(`{base}/api-ws/v1/inference`, `run-task` → `continue-task` → `finish-task`).
Choose it with `TTS_PROVIDER=qwen_tts`; the local adapter stays the default.

| Variable | Required | Notes |
| --- | --- | --- |
| `TTS_API_KEY` | one of the three | Highest precedence |
| `DASHSCOPE_API_KEY` | one of the three | Shared with realtime |
| `OMNI_API_KEY` | one of the three | Realtime-oriented alias |
| `QWEN_TTS_URL` | no | Explicit base URL; wins over the workspace form |
| `DASHSCOPE_WORKSPACE_ID` | no | Builds `https://<workspace>.<region>.maas.aliyuncs.com` |
| `DASHSCOPE_REGION` | no | Default `ap-southeast-1` |
| `QWEN_TTS_MODEL` | no | Default `qwen-audio-3.1-tts-plus` |

`VoiceSpec.style` may carry a known model id to override the model for one
call; an ordinary style such as `cheerful` is ignored. HTTP status mapping is
shared with every other HTTP adapter (`401/403` → `ProviderAuthError`, `429` →
`ProviderRateLimited`, `5xx`/transport → `ProviderUnavailable`).

**TODO(verify):** the DashScope TTS endpoint, payload shape, default voice and
24 kHz sample rate have not been probed against a live account. Treat them as
unverified until a live probe is recorded in this repository.

## RealtimeVoiceProvider

`src/providers/realtime.py` models full-duplex voice sessions (v1.1). There is
no default adapter: bind one explicitly, or select the bundled Qwen adapter.
`resolve_or_none("realtime")` stays `None` until then, so a shared vendor key
cannot silently turn realtime on.

```python
from src.providers.realtime import (
    RealtimeEvent, RealtimeSession, RealtimeSessionConfig, RealtimeVoiceProvider,
)


class MyRealtime:
    name = "my-realtime"

    async def open_session(self, cfg: RealtimeSessionConfig) -> RealtimeSession: ...
    def capabilities(self) -> dict[str, bool]: ...  # full_duplex, barge_in, tool_calling, video, sip
    async def close(self) -> None: ...
```

`RealtimeSessionConfig` carries `tenant_id`, `channel` (`whatsapp_call`,
`webchat`, `sip`), language, voice/model, system prompt, tool schemas,
`turn_detection`, sample rates, `max_duration_s` and `record_audio` (privacy
default: `False`). Sessions emit `RealtimeEvent`s of type `session.ready`,
`audio.in`, `audio.out`, `transcript.in`, `transcript.out`, `tool.call`,
`tool.result`, `turn.end`, `error`, `closed`.

### Bundled Qwen realtime adapter

`src/providers/qwen_realtime.py` connects to
`wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime`, performs the
`session.created` → `session.update` → `session.updated` handshake, and maps
server events onto `RealtimeEvent`s (audio deltas, transcripts, barge-in,
tool calls with de-duplication, turn end, errors). Qwen-Audio 3.x models use
flat session fields with `smart_turn_v2`; rollback Omni models use a nested
`audio` object with `semantic_vad`. Server VAD is the only supported turn
detection mode.

| Variable | Required | Notes |
| --- | --- | --- |
| `OMNI_API_KEY` | one of the two | Highest precedence |
| `DASHSCOPE_API_KEY` | one of the two | Shared with TTS |
| `QWEN_REALTIME_URL` | no | Default `wss://dashscope-intl.aliyuncs.com/api-ws/v1/realtime` |
| `QWEN_REALTIME_MODEL` | no | Default `qwen-audio-3.1-realtime-flash` |

Enable it with `REALTIME_PROVIDER=qwen_realtime` (or `registry.bind("realtime", ...)`).

## ProviderRegistry

`src/providers/registry.py` owns the process-wide bindings.

```python
from src.providers.registry import get_registry, register, reset_registry

registry = get_registry()

registry.bind("llm", my_provider)          # validates the Protocol
registry.resolve("llm")                    # bound, else default, else raises
registry.resolve_or_none("llm")            # None when unconfigured
registry.available("stt")                  # bool
registry.status()                          # non-secret JSON-friendly summary
registry.env("LLM_MODEL")                  # env source (injectable in tests)
```

- `ProviderRegistry(environ={...})` accepts an injected mapping for
  deterministic tests.
- Module-level helpers `register(kind, provider)` and `reset_registry()` operate
  on the singleton used by the running app.
- `status()` returns, per kind,
  `{"configured": bool, "provider": name, "capabilities": {...}}` or
  `{"configured": false, "reason": "..."}`. Secrets and URLs are never included.

The authenticated endpoint `GET /api/providers/status` exposes `status()` plus
non-secret `env_hints` for operators.

## Selecting an adapter

Resolution order per kind: a runtime `bind()` → `configure()` → the
`<KIND>_PROVIDER` env variable → the built-in default. Defaults preserve the
configuration-free install:

```text
LLM_PROVIDER=openai_compat      (env: LLM_BASE_URL)
STT_PROVIDER=local_whisper      (env: STT_BASE_URL)
TTS_PROVIDER=local_kokoro       (env: TTS_BASE_URL)
REALTIME_PROVIDER=              (none by default)
```

Each adapter still raises `ProviderNotConfigured` when its own endpoint or key
is empty, and an unknown `<KIND>_PROVIDER` value degrades to the same typed
error instead of crashing at boot. `realtime` has no default on purpose: it is
active only when selected or bound.

```python
registry = get_registry()
registry.selected("tts")                 # "local_kokoro" when nothing is set
registry.configure("tts", "qwen_tts")    # runtime choice, overrides env
registry.configure("tts", model="qwen-audio-3.1-tts-flash")
registry.configure("tts")                # back to env/default
registry.with_model("llm", "qwen3.8-plus")  # one-shot, selection unchanged
```

## Writing a custom adapter

Below is a complete LLM adapter for a fictional vendor. The same shape applies
to STT, TTS and realtime.

```python
# my_company/providers/acme_llm.py
from __future__ import annotations

from collections.abc import AsyncIterator

import httpx

from src.providers.base import (
    ProviderAuthError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    Usage,
)
from src.providers.llm import LLMDelta, LLMProvider, LLMRequest, LLMResponse


class AcmeLLM:
    name = "acme-llm"

    def __init__(self, base_url: str, api_key: str, model: str = "acme-small") -> None:
        if not (base_url and api_key):
            raise ProviderNotConfigured("ACME_BASE_URL and ACME_API_KEY are required")
        self._http = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=8.0)
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._model = model

    async def complete(self, req: LLMRequest) -> LLMResponse:
        payload = {
            "model": req.model or self._model,
            "messages": [m.model_dump(exclude_none=True) for m in req.messages],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        try:
            res = await self._http.post(
                "/chat/completions", json=payload, headers=self._headers
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeout("acme timed out") from exc
        if res.status_code in (401, 403):
            raise ProviderAuthError("acme rejected the credentials")
        if res.status_code == 429:
            raise ProviderRateLimited("acme rate limited")
        res.raise_for_status()
        data = res.json()
        return LLMResponse(
            text=data["choices"][0]["message"].get("content") or "",
            usage=Usage(
                input_tokens=data.get("usage", {}).get("prompt_tokens", 0),
                output_tokens=data.get("usage", {}).get("completion_tokens", 0),
            ),
            provider=self.name,
            model=data.get("model", self._model),
        )

    async def stream(self, req: LLMRequest) -> AsyncIterator[LLMDelta]:
        response = await self.complete(req)  # replace with real SSE parsing
        yield LLMDelta(text=response.text, finish_reason="stop")

    def capabilities(self) -> dict[str, bool]:
        return {
            "streaming": False, "tools": False, "json_mode": True,
            "vision": False, "reasoning": False,
        }

    async def close(self) -> None:
        await self._http.aclose()
```

Register it once during application startup, before the first request:

```python
# src/__init__.py or your own entrypoint
import os

from src.providers.registry import register
from my_company.providers.acme_llm import AcmeLLM

register(
    "llm",
    AcmeLLM(
        base_url=os.environ.get("ACME_BASE_URL", ""),
        api_key=os.environ.get("ACME_API_KEY", ""),
        model=os.environ.get("ACME_MODEL", "acme-small"),
    ),
)
```

`register()` validates the object against the `LLMProvider` protocol and raises
`ProviderUnsupported` if a method is missing. Bindings win over the default
factory, so you can also override the bundled OpenAI-compatible adapter without
touching core code.

Guidelines for adapter authors:

- Read configuration from the environment **at construction**, never at import
  time, so tests can inject values.
- Map every failure onto the typed errors; do not leak vendor response bodies.
- Keep credentials out of `repr`, logs and raised messages.
- Report honest capabilities — the UI uses them to hide unsupported controls.
- Release HTTP clients in `close()`; the app closes providers on shutdown.

## Testing adapters

Use `httpx.MockTransport` (as `tests/test_providers_contract.py` does) so tests
need no network and no keys:

```python
import asyncio, json, httpx
from src.providers.llm import LLMMessage, LLMRequest
from my_company.providers.acme_llm import AcmeLLM

def test_complete_maps_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "model": "acme-small",
            "choices": [{"message": {"content": "Halo"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        })

    provider = AcmeLLM("https://acme.test/v1", "test-key")
    provider._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    response = asyncio.run(provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="Hi")])))
    assert response.text == "Halo"
    assert response.usage.output_tokens == 2
```

The stubs in `src/providers/stub.py` implement every protocol and are useful for
end-to-end tests: `StubLLMProvider`, `StubSTTProvider`, `StubTTSProvider`,
`StubRealtimeVoiceProvider`.

## Checklist

- [ ] Implements the full protocol (all methods, structural check passes).
- [ ] `capabilities()` is accurate.
- [ ] Errors map to the typed hierarchy; no vendor payloads leak.
- [ ] `close()` releases resources.
- [ ] Configuration comes from env, with `ProviderNotConfigured` when missing.
- [ ] Contract test added under `tests/` using `MockTransport` or the stubs.
- [ ] `uv run ruff check src/ tests/ && uv run pytest -q` passes.
- [ ] Documentation updated (this file, `.env.example`, `README.md` when relevant).
