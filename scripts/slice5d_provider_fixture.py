#!/usr/bin/env python3
"""Provider payload fixture for slice 5d: the exact outbound request per call.

Run on two trees and compare byte for byte::

    python scripts/slice5d_provider_fixture.py artifacts/slice5d_provider_base.json
    python scripts/slice5d_provider_fixture.py artifacts/slice5d_provider_after.json
    cmp artifacts/slice5d_provider_base.json artifacts/slice5d_provider_after.json

Point it at another checkout with ``SLICE5D_ROOT``::

    SLICE5D_ROOT=/path/to/base python scripts/slice5d_provider_fixture.py out.json

Every case drives ``OpenAICompatProvider`` with injected fake HTTP clients, so
no network I/O happens. The fixture records the URL, the request body and the
request headers (``Authorization`` redacted) the provider hands to httpx, plus
the timeout, then the parsed response. That is the surface a silent
``temperature``/``max_tokens``/header change would move: the body is dumped as
JSON, not summarised.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("SLICE5D_ROOT") or Path(__file__).resolve().parent.parent).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

for _name in (
    "LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_TEMPERATURE",
    "LLM_MAX_TOKENS", "LLM_READ_TIMEOUT_S", "QWEN_BASE_URL", "QWEN_API_KEY", "QWEN_MODEL",
):
    os.environ.pop(_name, None)

from src.providers.llm import (  # noqa: E402
    LLMMessage,
    LLMRequest,
    LLMToolCall,
    LLMToolSpec,
)
from src.providers.openai_compat import (  # noqa: E402
    OpenAICompatConfig,
    OpenAICompatProvider,
)

API_KEY = "sk-slice5d-do-not-log-0123456789"

CONFIG = OpenAICompatConfig(
    base_url="https://llm.example.test/v1",
    api_key=API_KEY,
    model="qwen3.8-flash",
    temperature=0.35,
    max_tokens=222,
    read_timeout_s=7.5,
    connect_timeout_s=3.5,
    extra_payload={"enable_thinking": False, "top_p": 0.9},
)

COMPLETE_BODY = {
    "model": "qwen3.8-flash-2026",
    "choices": [
        {
            "message": {
                "role": "assistant",
                "content": "Halo, ada yang bisa dibantu?",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "lookup", "arguments": "{\"q\": \"harga\"}"},
                    }
                ],
            },
            "finish_reason": "tool_calls",
        }
    ],
    "usage": {"prompt_tokens": 17, "completion_tokens": 9},
}

STREAM_LINES = [
    'data: {"choices": [{"delta": {"role": "assistant", "content": "Halo"}}]}',
    'data: {"choices": [{"delta": {"content": " dunia"}, "finish_reason": null}]}',
    'data: {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_9", '
    '"function": {"name": "lookup", "arguments": "{\\"q\\": \\"jam\\"}"}}]}}]}',
    'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}',
    "data: [DONE]",
    "",
]


class _Response:
    status_code = 200
    headers = {"x-slice5d": "fixture"}

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data

    def raise_for_status(self):
        return None


class _Stream:
    """Context manager over fixed SSE lines, async (contract) or sync (legacy)."""

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return _SyncStreamBody(self._lines)

    def __exit__(self, *exc):
        return False

    async def __aenter__(self):
        return _AsyncStreamBody(self._lines)

    async def __aexit__(self, *exc):
        return False


class _SyncStreamBody:
    status_code = 200
    headers = {}

    def __init__(self, lines):
        self._lines = lines

    def raise_for_status(self):
        return None

    def iter_lines(self):
        yield from self._lines


class _AsyncStreamBody:
    status_code = 200
    headers = {}

    def __init__(self, lines):
        self._lines = lines

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class Recorder:
    def __init__(self):
        self.requests: list[dict] = []

    def _record(self, method, url, headers, body, timeout):
        self.requests.append(
            {
                "method": method,
                "url": url,
                "headers": _redact(dict(headers or {})),
                "body": body,
                "timeout": _timeout(timeout),
            }
        )

    def stream(self, method, url, *, headers=None, json=None, timeout=None):
        self._record(method, url, headers, json, timeout)
        return _Stream(STREAM_LINES)


class SyncRecorder(Recorder):
    pass


class AsyncRecorder(Recorder):
    async def post(self, url, *, headers=None, json=None, timeout=None):
        self._record("POST", url, headers, json, timeout)
        return _Response(COMPLETE_BODY)


def _redact(headers):
    out = dict(headers)
    if out.get("Authorization"):
        out["Authorization"] = "Bearer <redacted>"
    return out


def _timeout(value):
    if value is None:
        return None
    return {
        "connect": value.connect,
        "read": value.read,
        "write": value.write,
        "pool": value.pool,
    }


def _tool():
    return LLMToolSpec(
        name="lookup",
        description="Look up business info",
        parameters={
            "type": "object",
            "properties": {"q": {"type": "string"}},
            "required": ["q"],
            "additionalProperties": False,
        },
    )


def _messages():
    return [
        LLMMessage(role="system", content="Anda adalah resepsionis."),
        LLMMessage(role="user", content="Berapa harganya?", name="pelanggan"),
        LLMMessage(
            role="assistant",
            content=None,
            tool_calls=[LLMToolCall(id="call_0", name="lookup", arguments={"q": "harga"})],
        ),
        LLMMessage(role="tool", content='{"harga": 100}', tool_call_id="call_0"),
    ]


def _dump_deltas(deltas):
    rows = []
    for delta in deltas:
        row = {"text": delta.text, "finish_reason": delta.finish_reason}
        if delta.tool_call is not None:
            row["tool_call"] = delta.tool_call.model_dump()
        rows.append(row)
    return rows


def _dump_response(response):
    return {
        "text": response.text,
        "tool_calls": [call.model_dump() for call in response.tool_calls],
        "finish_reason": response.finish_reason,
        "usage": {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
        },
        "provider": response.provider,
        "model": response.model,
    }


async def _complete_case(name, req, recorder):
    provider = OpenAICompatProvider(CONFIG, async_client=recorder)
    response = await provider.complete(req)
    return {"name": name, "requests": recorder.requests, "response": _dump_response(response)}


async def _stream_case(name, req, recorder):
    provider = OpenAICompatProvider(CONFIG, async_client=recorder)
    deltas = [delta async for delta in provider.stream(req)]
    return {"name": name, "requests": recorder.requests, "deltas": _dump_deltas(deltas)}


def _stream_raw_case(name, provider, recorder, kwargs):
    chunks = list(provider.stream_raw(**kwargs))
    return {"name": name, "requests": recorder.requests, "chunks": chunks}


async def main(out_path: str) -> None:
    cases = []

    recorder = AsyncRecorder()
    cases.append(
        await _complete_case(
            "complete/full",
            LLMRequest(
                messages=_messages(),
                model="qwen3.8-flash-2026",
                temperature=0.15,
                max_tokens=333,
                tools=[_tool()],
                tool_choice="required",
                response_format="json",
                stop=("\n\n", "###"),
                timeout_s=12.5,
            ),
            recorder,
        )
    )

    recorder = AsyncRecorder()
    cases.append(
        await _complete_case(
            "complete/default-model",
            LLMRequest(messages=[LLMMessage(role="user", content="satu kalimat")]),
            recorder,
        )
    )

    recorder = AsyncRecorder()
    cases.append(
        await _stream_case(
            "stream/tools",
            LLMRequest(
                messages=[LLMMessage(role="user", content="jam buka?")],
                temperature=0.55,
                max_tokens=120,
                tools=[_tool()],
                tool_choice="auto",
            ),
            recorder,
        )
    )

    sync = SyncRecorder()
    provider = OpenAICompatProvider(CONFIG, http_client=sync)
    cases.append(
        _stream_raw_case(
            "legacy/stream_raw",
            provider,
            sync,
            dict(
                messages=[{"role": "user", "content": "halo"}],
                response_format={"type": "json_object"},
                tools=[{"type": "function", "function": {"name": "lookup", "parameters": {}}}],
                tool_choice="auto",
                read_timeout_s=9.25,
                max_tokens=99,
                temperature=0.05,
            ),
        )
    )

    sync = SyncRecorder()
    provider = OpenAICompatProvider(CONFIG, http_client=sync)
    cases.append(
        _stream_raw_case(
            "legacy/stream_raw-minimal",
            provider,
            sync,
            dict(messages=[{"role": "user", "content": "ringkas"}], tools=[]),
        )
    )

    payload = {
        "config": {
            "base_url": CONFIG.base_url,
            "model": CONFIG.model,
            "temperature": CONFIG.temperature,
            "max_tokens": CONFIG.max_tokens,
            "read_timeout_s": CONFIG.read_timeout_s,
            "connect_timeout_s": CONFIG.connect_timeout_s,
            "extra_payload": dict(CONFIG.extra_payload),
            "chat_url": CONFIG.chat_url(),
            "headers": _redact(CONFIG.headers()),
        },
        "cases": cases,
    }
    Path(out_path).write_text(
        json.dumps(payload, indent=2, ensure_ascii=True, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out_path}: {len(cases)} cases")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(f"usage: {Path(__file__).name} <output.json>", file=sys.stderr)
        raise SystemExit(2)
    asyncio.run(main(sys.argv[1]))
