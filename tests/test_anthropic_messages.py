"""Native Anthropic Messages LLM adapter — protocol fixtures only.

Every fixture is an ``httpx.MockTransport`` handler: no socket is opened, no
external host is contacted, and no vendor SDK is involved. The handlers assert
the wire shape the adapter must produce (headers, body, URL) and return
Anthropic-shaped bodies/SSE that the adapter must map onto the internal
``LLMProvider`` contract.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

import httpx
import pytest

import src.providers.anthropic_messages as anthropic_module
from src.contracts.d24 import ChannelInboundEvent
from src.pipeline.turn import run_turn
from src.providers.anthropic_messages import (
    DEFAULT_API_VERSION,
    MAX_BODY_BYTES,
    MAX_TIMEOUT_S,
    AnthropicMessagesConfig,
    AnthropicMessagesProvider,
)
from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderNotConfigured,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
)
from src.providers.llm import (
    LLMMessage,
    LLMProvider,
    LLMRequest,
    LLMToolCall,
    LLMToolSpec,
)
from src.providers.openai_compat import OpenAICompatProvider
from src.providers.registry import ProviderRegistry

API = "https://anthropic.test"
KEY = "sk-ant-test-only-not-a-real-key-0001"
SECRET_BODY = "UPSTREAM-BODY-MUST-NOT-LEAK"


def _config(**overrides) -> AnthropicMessagesConfig:
    values = {
        "base_url": API,
        "api_key": KEY,
        "model": "fixture-model",
        "read_timeout_s": 2.0,
    }
    values.update(overrides)
    return AnthropicMessagesConfig(**values)


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
        trust_env=False,
    )


def _run(coro):
    return asyncio.run(coro)


def _text_response(text: str = "Hello", stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_fixture",
        "type": "message",
        "role": "assistant",
        "model": "fixture-model",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 3},
    }


def _sse(*events: tuple[str, dict]) -> bytes:
    chunks = []
    for name, payload in events:
        chunks.append(f"event: {name}\n")
        chunks.append(f"data: {json.dumps(payload)}\n\n")
    return "".join(chunks).encode()


class _ChunkStream(httpx.AsyncByteStream):
    """A deliberately chunked response that records how much was consumed."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.consumed = 0

    async def __aiter__(self):
        for chunk in self._chunks:
            self.consumed += len(chunk)
            yield chunk


def _message_start(model: str = "fixture-model") -> tuple[str, dict]:
    return (
        "message_start",
        {
            "type": "message_start",
            "message": {
                "id": "msg_fixture",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 11, "output_tokens": 0},
            },
        },
    )


# ---------------------------------------------------------------------------
# Request mapping
# ---------------------------------------------------------------------------


def test_complete_maps_system_history_tools_and_usage():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["headers"] = {key.lower(): value for key, value in request.headers.items()}
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_text_response())

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return await provider.complete(
                LLMRequest(
                    messages=[
                        LLMMessage(role="system", content="You are the receptionist."),
                        LLMMessage(role="system", content="Be brief."),
                        LLMMessage(role="user", content="Halo"),
                    ],
                    tools=[
                        LLMToolSpec(
                            name="escalate",
                            description="Ask staff to take over.",
                            parameters={
                                "type": "object",
                                "properties": {"reason": {"type": "string"}},
                            },
                        )
                    ],
                    tool_choice="required",
                    stop=["END"],
                    max_tokens=64,
                )
            )
        finally:
            await client.aclose()

    response = _run(run())

    assert seen["url"] == f"{API}/v1/messages"
    assert seen["headers"]["x-api-key"] == KEY
    assert seen["headers"]["anthropic-version"] == DEFAULT_API_VERSION
    assert "authorization" not in seen["headers"]
    body = seen["body"]
    assert body["system"] == "You are the receptionist.\n\nBe brief."
    assert body["messages"] == [{"role": "user", "content": "Halo"}]
    assert body["tools"] == [
        {
            "name": "escalate",
            "description": "Ask staff to take over.",
            "input_schema": {
                "type": "object",
                "properties": {"reason": {"type": "string"}},
            },
        }
    ]
    assert body["tool_choice"] == {"type": "any"}
    assert body["stop_sequences"] == ["END"]
    assert body["max_tokens"] == 64
    # 2026-10-21 removed temperature/top_p/top_k; sending one is a 400.
    assert "temperature" not in body
    assert "top_p" not in body
    assert "top_k" not in body

    assert response.text == "Hello"
    assert response.finish_reason == "stop"
    assert response.usage.input_tokens == 11
    assert response.usage.output_tokens == 3
    assert response.provider == "anthropic_messages"
    assert response.model == "fixture-model"


def test_assistant_tool_calls_and_tool_results_map_to_content_blocks():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return httpx.Response(
                200,
                json={
                    "id": "msg_fixture_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "fixture-model",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "escalate",
                            "input": {"reason": "human"},
                        }
                    ],
                    "stop_reason": "tool_use",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 9, "output_tokens": 5},
                },
            )
        return httpx.Response(200, json=_text_response("Staff informed."))

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            first = await provider.complete(
                LLMRequest(messages=[LLMMessage(role="user", content="I need a human")])
            )
            second = await provider.complete(
                LLMRequest(
                    messages=[
                        LLMMessage(role="user", content="I need a human"),
                        LLMMessage(
                            role="assistant",
                            content=None,
                            tool_calls=list(first.tool_calls),
                        ),
                        LLMMessage(
                            role="tool",
                            tool_call_id="toolu_1",
                            name="escalate",
                            content='{"ok": true}',
                        ),
                    ]
                )
            )
            return first, second
        finally:
            await client.aclose()

    first, second = _run(run())

    assert first.finish_reason == "tool_calls"
    assert first.tool_calls[0].id == "toolu_1"
    assert first.tool_calls[0].name == "escalate"
    assert first.tool_calls[0].arguments == {"reason": "human"}

    assert seen[1]["messages"][1] == {
        "role": "assistant",
        "content": [
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "escalate",
                "input": {"reason": "human"},
            }
        ],
    }
    assert seen[1]["messages"][2] == {
        "role": "user",
        "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": '{"ok": true}'}],
    }
    assert second.text == "Staff informed."


def test_consecutive_tool_results_are_grouped_into_one_user_turn():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_text_response("done"))

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return await provider.complete(
                LLMRequest(
                    messages=[
                        LLMMessage(role="user", content="run both"),
                        LLMMessage(
                            role="assistant",
                            content=None,
                            tool_calls=[
                                LLMToolCall(id="toolu_1", name="a", arguments={"x": 1}),
                                LLMToolCall(id="toolu_2", name="b", arguments={"y": 2}),
                            ],
                        ),
                        LLMMessage(role="tool", tool_call_id="toolu_1", content="one"),
                        LLMMessage(role="tool", tool_call_id="toolu_2", content="two"),
                    ]
                )
            )
        finally:
            await client.aclose()

    _run(run())
    assert seen["body"]["messages"][2] == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": "one"},
            {"type": "tool_result", "tool_use_id": "toolu_2", "content": "two"},
        ],
    }


def test_tool_choice_variants_and_no_tools_omit_fields():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=_text_response("ok"))

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)
    tool = LLMToolSpec(name="t", description="", parameters={"type": "object"})

    async def run():
        try:
            await provider.complete(
                LLMRequest(messages=[LLMMessage(role="user", content="a")], tool_choice="auto")
            )
            await provider.complete(
                LLMRequest(
                    messages=[LLMMessage(role="user", content="a")],
                    tools=[tool],
                    tool_choice="none",
                )
            )
            await provider.complete(
                LLMRequest(
                    messages=[LLMMessage(role="user", content="a")],
                    tools=[tool],
                    tool_choice="required",
                )
            )
        finally:
            await client.aclose()

    _run(run())
    assert "tools" not in seen[0]
    assert "tool_choice" not in seen[0]
    assert seen[1]["tools"] == [{"name": "t", "input_schema": {"type": "object"}}]
    assert seen[1]["tool_choice"] == {"type": "none"}
    assert seen[2]["tool_choice"] == {"type": "any"}


def test_response_format_json_is_typed_unsupported_before_any_request():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_text_response())

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            await provider.complete(
                LLMRequest(
                    messages=[LLMMessage(role="user", content="json")],
                    response_format="json",
                )
            )
        finally:
            await client.aclose()

    with pytest.raises(ProviderUnsupported):
        _run(run())
    assert calls == 0


def test_request_model_override_wins():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_text_response())

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return await provider.complete(
                LLMRequest(
                    messages=[LLMMessage(role="user", content="hi")],
                    model="fixture-model-override",
                )
            )
        finally:
            await client.aclose()

    _run(run())
    assert seen["body"]["model"] == "fixture-model-override"


def test_with_model_changes_only_the_model():
    client = _client(lambda request: httpx.Response(200, json=_text_response()))
    provider = AnthropicMessagesProvider(_config(), async_client=client)
    swapped = provider.with_model("fixture-model-2")
    assert swapped.config().model == "fixture-model-2"
    assert swapped.config().api_key == KEY
    assert swapped.config().messages_url() == provider.config().messages_url()
    asyncio.run(client.aclose())


# ---------------------------------------------------------------------------
# Non-streaming response mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stop_reason", "expected"),
    [
        ("end_turn", "stop"),
        ("stop_sequence", "stop"),
        ("max_tokens", "length"),
        ("tool_use", "tool_calls"),
        ("refusal", "content_filter"),
        ("model_context_window_exceeded", "length"),
        ("pause_turn", "pause_turn"),
    ],
)
def test_finish_reason_mapping(stop_reason, expected):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_text_response("x", stop_reason=stop_reason))

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return await provider.complete(
                LLMRequest(messages=[LLMMessage(role="user", content="hi")])
            )
        finally:
            await client.aclose()

    assert _run(run()).finish_reason == expected


def test_multiple_text_blocks_concatenate_and_unknown_blocks_are_ignored():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "msg_fixture",
                "type": "message",
                "role": "assistant",
                "model": "fixture-model",
                "content": [
                    {"type": "thinking", "thinking": "not exposed"},
                    {"type": "text", "text": "Hel"},
                    {"type": "text", "text": "lo"},
                ],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 2},
            },
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return await provider.complete(
                LLMRequest(messages=[LLMMessage(role="user", content="hi")])
            )
        finally:
            await client.aclose()

    assert _run(run()).text == "Hello"


# ---------------------------------------------------------------------------
# Streaming
# ---------------------------------------------------------------------------


def test_stream_text_deltas_ping_unknown_events_and_finish():
    sse = _sse(
        _message_start(),
        ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}}),
        ("ping", {"type": "ping"}),
        ("future_event", {"type": "future_event", "whatever": True}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 3}}),
        ("message_stop", {"type": "message_stop"}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [
                delta
                async for delta in provider.stream(
                    LLMRequest(messages=[LLMMessage(role="user", content="hi")])
                )
            ]
        finally:
            await client.aclose()

    deltas = _run(run())
    assert "".join(delta.text for delta in deltas) == "Hello"
    assert [delta.finish_reason for delta in deltas if delta.finish_reason] == ["stop"]


def test_stream_assembles_split_tool_json_at_block_stop():
    sse = _sse(
        _message_start(),
        ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "escalate", "input": {}}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"reason":'}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '"human"}'}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": None}, "usage": {"output_tokens": 8}}),
        ("message_stop", {"type": "message_stop"}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [
                delta
                async for delta in provider.stream(
                    LLMRequest(messages=[LLMMessage(role="user", content="hi")])
                )
            ]
        finally:
            await client.aclose()

    deltas = _run(run())
    tool_calls = [delta.tool_call for delta in deltas if delta.tool_call]
    assert len(tool_calls) == 1
    assert tool_calls[0] == LLMToolCall(id="toolu_1", name="escalate", arguments={"reason": "human"})
    assert [delta.finish_reason for delta in deltas if delta.finish_reason] == ["tool_calls"]


def test_stream_malformed_tool_json_is_typed_error():
    sse = _sse(
        _message_start(),
        ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "escalate", "input": {}}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"reason":'}}),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        ("message_stop", {"type": "message_stop"}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    with pytest.raises(ProviderError):
        _run(run())


def test_stream_unexpected_end_is_typed_unavailable():
    sse = _sse(
        _message_start(),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "partial"}}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    with pytest.raises(ProviderUnavailable):
        _run(run())


def test_stream_error_event_maps_typed_without_message_text():
    sse = _sse(
        ("error", {"type": "error", "error": {"type": "overloaded_error", "message": SECRET_BODY}}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    with pytest.raises(ProviderUnavailable) as excinfo:
        _run(run())
    assert SECRET_BODY not in str(excinfo.value)


def test_stream_known_error_uses_fixed_message_not_upstream_enum():
    sse = _sse(
        ("error", {"type": "error", "error": {"type": "overloaded_error", "message": SECRET_BODY}}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    with pytest.raises(ProviderUnavailable) as excinfo:
        _run(run())
    assert str(excinfo.value) == "Anthropic stream overloaded"
    assert "overloaded_error" not in str(excinfo.value)
    assert SECRET_BODY not in str(excinfo.value)


def test_stream_unknown_error_type_uses_fixed_generic_message():
    injected = "evil-type https://internal.example/secret"
    sse = _sse(
        ("error", {"type": "error", "error": {"type": injected, "message": SECRET_BODY}}),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    with pytest.raises(ProviderError) as excinfo:
        _run(run())
    assert str(excinfo.value) == "Anthropic stream error"
    assert injected not in str(excinfo.value)
    assert "internal.example" not in str(excinfo.value)
    assert SECRET_BODY not in str(excinfo.value)


def test_stream_no_newline_oversize_is_bounded_before_buffering():
    chunk = b"x" * 65_536
    stream = _ChunkStream([chunk] * 64)  # 4 MiB, deliberately no newline.

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, stream=stream, headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    with pytest.raises(ProviderError):
        _run(run())
    assert stream.consumed < len(chunk) * 64
    assert stream.consumed <= MAX_BODY_BYTES + len(chunk)


def test_stream_survives_lines_split_across_chunks_and_multiline_data():
    sse = _sse(
        _message_start(),
        ("ping", {"type": "ping"}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}}),
        ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 2}}),
        ("message_stop", {"type": "message_stop"}),
    )
    chunks = [sse[:7], sse[7:41], sse[41:113], sse[113:]]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, stream=_ChunkStream(chunks), headers={"content-type": "text/event-stream"}
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            return [delta async for delta in provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))]
        finally:
            await client.aclose()

    deltas = _run(run())
    assert "".join(delta.text for delta in deltas) == "Hello"


# ---------------------------------------------------------------------------
# Errors, redirects, timeouts, body cap
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (400, ProviderError),
        (401, ProviderAuthError),
        (403, ProviderAuthError),
        (404, ProviderError),
        (408, ProviderTimeout),
        (413, ProviderError),
        (422, ProviderError),
        (429, ProviderRateLimited),
        (500, ProviderUnavailable),
        (504, ProviderTimeout),
        (529, ProviderUnavailable),
    ],
)
def test_http_status_maps_to_typed_error_without_body(status, error_type):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            json={"error": {"type": "fixture_error", "message": SECRET_BODY}},
            headers={"retry-after": "7"},
        )

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            await provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        finally:
            await client.aclose()

    with pytest.raises(error_type) as excinfo:
        _run(run())
    assert SECRET_BODY not in str(excinfo.value)
    if isinstance(excinfo.value, ProviderRateLimited):
        assert excinfo.value.retry_after_s == 7.0


def test_redirect_is_refused_without_following():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(302, headers={"location": "https://elsewhere.test/v1/messages"})

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            await provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        finally:
            await client.aclose()

    with pytest.raises(ProviderError):
        _run(run())
    assert calls == 1


def test_timeout_maps_to_provider_timeout_without_body():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(SECRET_BODY)

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(read_timeout_s=0.2), async_client=client)

    async def run():
        try:
            await provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        finally:
            await client.aclose()

    with pytest.raises(ProviderTimeout) as excinfo:
        _run(run())
    assert SECRET_BODY not in str(excinfo.value)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__suppress_context__ is True


def test_transport_error_does_not_chain_request_or_url():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed to reach {API}/v1/messages")

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            await provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        finally:
            await client.aclose()

    with pytest.raises(ProviderUnavailable) as excinfo:
        _run(run())
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__suppress_context__ is True
    assert "anthropic.test" not in str(excinfo.value)


def test_oversized_body_is_refused():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * (MAX_BODY_BYTES + 1))

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            await provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        finally:
            await client.aclose()

    with pytest.raises(ProviderError) as excinfo:
        _run(run())
    assert "size" in str(excinfo.value).lower()


def test_malformed_json_is_typed_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not json")

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    async def run():
        try:
            await provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        finally:
            await client.aclose()

    with pytest.raises(ProviderError) as excinfo:
        _run(run())
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__suppress_context__ is True


# ---------------------------------------------------------------------------
# Endpoint and config validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://api.anthropic.com",
        "http://10.0.0.5/v1",
        "http://192.168.1.10/v1",
        "http://0.0.0.0:8080",
        "http://169.254.169.254",
        "ftp://api.anthropic.com",
        "https://user:pass@api.anthropic.com",
        "https://api.anthropic.com?x=1",
        "https://api.anthropic.com#frag",
        "https://api.anthropic.com/v1/messages",
        "https://api.anthropic.com/other",
    ],
)
def test_config_rejects_unsafe_or_arbitrary_endpoints(url):
    with pytest.raises(ValueError):
        _config(base_url=url)


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("https://api.anthropic.com", "https://api.anthropic.com/v1/messages"),
        ("https://api.anthropic.com/", "https://api.anthropic.com/v1/messages"),
        ("https://api.anthropic.com/v1", "https://api.anthropic.com/v1/messages"),
        ("https://api.anthropic.com/v1/", "https://api.anthropic.com/v1/messages"),
        ("http://127.0.0.1:43123", "http://127.0.0.1:43123/v1/messages"),
        ("http://127.0.0.1:43123/v1", "http://127.0.0.1:43123/v1/messages"),
        ("http://localhost:43123/v1", "http://localhost:43123/v1/messages"),
        ("http://[::1]:43123/v1", "http://[::1]:43123/v1/messages"),
    ],
)
def test_config_accepts_cloud_https_and_bounded_loopback(base_url, expected):
    config = _config(base_url=base_url)
    assert config.messages_url() == expected


def test_config_from_env_requires_endpoint_key_and_model(monkeypatch):
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "ANTHROPIC_VERSION"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ProviderNotConfigured):
        AnthropicMessagesConfig.from_env()

    monkeypatch.setenv("LLM_BASE_URL", API)
    with pytest.raises(ProviderNotConfigured):
        AnthropicMessagesConfig.from_env()

    monkeypatch.setenv("LLM_API_KEY", KEY)
    with pytest.raises(ProviderNotConfigured):
        AnthropicMessagesConfig.from_env()

    monkeypatch.setenv("LLM_MODEL", "fixture-model")
    config = AnthropicMessagesConfig.from_env()
    assert config.api_version == DEFAULT_API_VERSION
    assert config.messages_url() == f"{API}/v1/messages"


def test_pinned_version_is_the_documented_current_version():
    # Verified from https://platform.claude.com/docs/en/api/versioning.
    assert DEFAULT_API_VERSION == "2026-10-21"


def test_invalid_version_override_is_refused(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", API)
    monkeypatch.setenv("LLM_API_KEY", KEY)
    monkeypatch.setenv("LLM_MODEL", "fixture-model")
    monkeypatch.setenv("ANTHROPIC_VERSION", "not-a-date")
    with pytest.raises(ProviderNotConfigured):
        AnthropicMessagesConfig.from_env()


def test_header_injection_in_key_is_refused():
    with pytest.raises(ValueError):
        _config(api_key="key\r\nx-injected: yes")


def test_timeout_budget_is_capped_even_if_configured_higher():
    config = _config(read_timeout_s=9_999.0, connect_timeout_s=9_999.0)
    assert config.read_timeout_s == MAX_TIMEOUT_S
    assert config.connect_timeout_s <= 30.0


# ---------------------------------------------------------------------------
# Registry: opt-in only, existing default preserved
# ---------------------------------------------------------------------------


def test_registry_default_still_resolves_openai_compat():
    registry = ProviderRegistry(
        environ={
            "LLM_BASE_URL": "https://llm.test/v1",
            "LLM_API_KEY": "k",
            "LLM_MODEL": "m",
        }
    )
    assert isinstance(registry.resolve("llm"), OpenAICompatProvider)


def test_registry_selects_anthropic_messages_only_when_explicitly_chosen():
    registry = ProviderRegistry(
        environ={
            "LLM_PROVIDER": "anthropic_messages",
            "LLM_BASE_URL": API,
            "LLM_API_KEY": KEY,
            "LLM_MODEL": "fixture-model",
        }
    )
    provider = registry.resolve("llm")
    assert isinstance(provider, AnthropicMessagesProvider)
    assert isinstance(provider, LLMProvider)
    assert provider.capabilities()["streaming"] is True
    assert provider.capabilities()["tools"] is True
    assert provider.capabilities()["json_mode"] is False


def test_registry_anthropic_missing_model_stays_typed():
    registry = ProviderRegistry(
        environ={
            "LLM_PROVIDER": "anthropic_messages",
            "LLM_BASE_URL": API,
            "LLM_API_KEY": KEY,
        }
    )
    with pytest.raises(ProviderNotConfigured):
        registry.resolve("llm")


def test_registry_unknown_llm_provider_stays_typed():
    registry = ProviderRegistry(
        environ={
            "LLM_PROVIDER": "not_an_adapter",
            "LLM_BASE_URL": API,
            "LLM_API_KEY": KEY,
            "LLM_MODEL": "fixture-model",
        }
    )
    with pytest.raises(ProviderNotConfigured):
        registry.resolve("llm")


def test_bound_anthropic_provider_serves_the_default_turn_pipeline():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_text_response("Halo dari Anthropic."))

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)
    registry = ProviderRegistry(environ={})
    registry.bind("llm", provider)
    event = ChannelInboundEvent(
        channel="webchat",
        tenant_id="t1",
        event_id="evt-anthropic-1",
        kind="message",
        sender="visitor-1",
        recipient="site-1",
        occurred_at=datetime.now(UTC),
        text="Halo",
    )

    async def run():
        try:
            return await run_turn("t1", event, registry=registry)
        finally:
            await client.aclose()

    result = _run(run())
    assert result.ok is True
    assert result.text == "Halo dari Anthropic."


def _owned_client_factory(monkeypatch, handler, clients: list[httpx.AsyncClient]):
    def factory() -> httpx.AsyncClient:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=False,
            trust_env=False,
        )
        clients.append(client)
        return client

    monkeypatch.setattr(anthropic_module, "_new_client", factory, raising=False)


def test_owned_client_is_closed_after_complete(monkeypatch):
    clients: list[httpx.AsyncClient] = []
    _owned_client_factory(
        monkeypatch,
        lambda request: httpx.Response(200, json=_text_response()),
        clients,
    )
    provider = AnthropicMessagesProvider(_config())

    _run(provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")])))

    assert len(clients) == 1
    assert clients[0].is_closed is True


def test_owned_client_is_closed_after_timeout(monkeypatch):
    clients: list[httpx.AsyncClient] = []

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    _owned_client_factory(monkeypatch, handler, clients)
    provider = AnthropicMessagesProvider(_config())

    with pytest.raises(ProviderTimeout):
        _run(provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")])))
    assert len(clients) == 1
    assert clients[0].is_closed is True


def test_owned_client_is_closed_after_stream_timeout(monkeypatch):
    clients: list[httpx.AsyncClient] = []

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    _owned_client_factory(monkeypatch, handler, clients)
    provider = AnthropicMessagesProvider(_config())

    async def run():
        return [
            delta
            async for delta in provider.stream(
                LLMRequest(messages=[LLMMessage(role="user", content="hi")])
            )
        ]

    with pytest.raises(ProviderTimeout):
        _run(run())
    assert len(clients) == 1
    assert clients[0].is_closed is True


def test_owned_client_is_closed_when_stream_generator_closes_early(monkeypatch):
    sse = _sse(
        _message_start(),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "one"}}),
        ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "two"}}),
        ("message_stop", {"type": "message_stop"}),
    )
    clients: list[httpx.AsyncClient] = []
    _owned_client_factory(
        monkeypatch,
        lambda request: httpx.Response(
            200, content=sse, headers={"content-type": "text/event-stream"}
        ),
        clients,
    )
    provider = AnthropicMessagesProvider(_config())

    async def run():
        stream = provider.stream(LLMRequest(messages=[LLMMessage(role="user", content="hi")]))
        first = await anext(stream)
        await stream.aclose()
        return first

    first = _run(run())
    assert first.text == "one"
    assert len(clients) == 1
    assert clients[0].is_closed is True


def test_injected_client_is_not_closed_by_the_adapter():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_text_response())

    client = _client(handler)
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    _run(provider.complete(LLMRequest(messages=[LLMMessage(role="user", content="hi")])))
    assert client.is_closed is False
    asyncio.run(client.aclose())


def test_close_does_not_close_the_injected_client():
    client = _client(lambda request: httpx.Response(200, json=_text_response()))
    provider = AnthropicMessagesProvider(_config(), async_client=client)

    _run(provider.close())
    assert client.is_closed is False
    asyncio.run(client.aclose())


def test_registry_builds_a_fresh_provider_per_resolve():
    registry = ProviderRegistry(
        environ={
            "LLM_PROVIDER": "anthropic_messages",
            "LLM_BASE_URL": API,
            "LLM_API_KEY": KEY,
            "LLM_MODEL": "fixture-model",
        }
    )
    first = registry.resolve("llm")
    second = registry.resolve("llm")
    assert isinstance(first, AnthropicMessagesProvider)
    assert isinstance(second, AnthropicMessagesProvider)
    assert first is not second
