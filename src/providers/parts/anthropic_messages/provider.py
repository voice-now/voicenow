"""The Anthropic Messages adapter: per-request client lifecycle and streaming.

Part of :mod:`src.providers.anthropic_messages`; imported by the facade.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

import httpx

from src.providers.base import (
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    ProviderUnsupported,
)
from src.providers.llm import LLMDelta, LLMRequest, LLMResponse, LLMToolCall

import src.providers.anthropic_messages as _facade  # late-bound patch seam
from src.providers.parts.anthropic_messages.settings import (
    ADAPTER_NAME,
    AnthropicMessagesConfig,
)
from src.providers.parts.anthropic_messages.wire import (
    _bounded_lines,
    _delta_finish_reason,
    _event_index,
    _parse_tool_input,
    _payload,
    _raise_for_status,
    _read_limited,
    _read_timeout,
    _response_from_message,
    _sse_payload,
    _stream_error,
)


def _new_client() -> httpx.AsyncClient:
    """A per-request client; it is closed by ``_http`` after every call."""
    return httpx.AsyncClient(follow_redirects=False, trust_env=False)


class AnthropicMessagesProvider:
    """``LLMProvider`` implementation over the Anthropic Messages wire format."""

    name = ADAPTER_NAME

    def __init__(
        self,
        config: AnthropicMessagesConfig | None = None,
        *,
        async_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._async_client = async_client
        self._owns_async_client = async_client is None

    def config(self) -> AnthropicMessagesConfig:
        return self._config or AnthropicMessagesConfig.from_env()

    @asynccontextmanager
    async def _http(self) -> AsyncIterator[httpx.AsyncClient]:
        """Yield the injected client, or a per-request client that is closed.

        Callers (registry -> turn/orchestrator) do not close a provider. A
        per-request client is therefore closed on success, timeout, error and
        early async-generator close. An injected client belongs to the caller
        and is never closed here.
        """
        if self._async_client is not None:
            yield self._async_client
            return
        client = _facade._new_client()
        try:
            yield client
        finally:
            await client.aclose()

    def with_model(self, model: str) -> AnthropicMessagesProvider:
        return AnthropicMessagesProvider(
            replace(self.config(), model=model),
            async_client=None if self._owns_async_client else self._async_client,
        )

    def capabilities(self) -> dict[str, bool]:
        # JSON mode, vision and reasoning are not implemented/proven here, so
        # they must not be advertised. Streaming and tools are implemented and
        # covered by the fixtures.
        return {
            "streaming": True,
            "tools": True,
            "json_mode": False,
            "vision": False,
            "reasoning": False,
        }

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if req.response_format == "json":
            raise ProviderUnsupported("Anthropic Messages has no response_format=json mode")
        config = self.config()
        payload = _payload(req, config, stream=False)
        try:
            async with self._http() as client:
                async with client.stream(
                    "POST",
                    config.messages_url(),
                    headers=config.headers(),
                    json=payload,
                    timeout=_read_timeout(req, config),
                ) as response:
                    _raise_for_status(response)
                    raw = await _read_limited(response)
        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderTimeout("Anthropic request timed out") from None
        except httpx.HTTPError:
            raise ProviderUnavailable("Anthropic transport error") from None

        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise ProviderError("Anthropic response was not valid JSON") from None
        return _response_from_message(data, req, config)

    async def stream(self, req: LLMRequest) -> AsyncIterator[LLMDelta]:
        if req.response_format == "json":
            raise ProviderUnsupported("Anthropic Messages has no response_format=json mode")
        config = self.config()
        payload = _payload(req, config, stream=True)
        try:
            async with self._http() as client:
                async with client.stream(
                    "POST",
                    config.messages_url(),
                    headers=config.headers(stream=True),
                    json=payload,
                    timeout=_read_timeout(req, config),
                ) as response:
                    _raise_for_status(response)
                    async for delta in self._iter_stream(response):
                        yield delta
        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderTimeout("Anthropic request timed out") from None
        except httpx.HTTPError:
            raise ProviderUnavailable("Anthropic transport error") from None

    async def _iter_stream(self, response: httpx.Response) -> AsyncIterator[LLMDelta]:
        """Parse named SSE events into ``LLMDelta``s.

        Text deltas pass through; tool input JSON is accumulated per content
        block and emitted once at ``content_block_stop`` because
        ``LLMToolCall.arguments`` is an object, not a partial string.
        """
        event_name: str | None = None
        data_lines: list[str] = []
        tool_blocks: dict[int, dict[str, Any]] = {}
        finish_emitted = False
        done = False

        async for line in _bounded_lines(response):
            if line == "":
                if data_lines:
                    payload = _sse_payload("\n".join(data_lines))
                    data_lines = []
                    event_type = str(payload.get("type") or event_name or "")
                    if event_type == "error":
                        raise _stream_error(payload)
                    if event_type == "content_block_start":
                        block = payload.get("content_block")
                        index = _event_index(payload.get("index"))
                        if isinstance(block, Mapping) and block.get("type") == "tool_use":
                            tool_blocks[index] = {
                                "id": str(block.get("id") or ""),
                                "name": str(block.get("name") or ""),
                                "parts": [],
                                "input": block.get("input")
                                if isinstance(block.get("input"), Mapping)
                                else {},
                            }
                    elif event_type == "content_block_delta":
                        index = _event_index(payload.get("index"))
                        delta = payload.get("delta")
                        if isinstance(delta, Mapping):
                            delta_type = delta.get("type")
                            if delta_type == "text_delta":
                                text = delta.get("text")
                                if isinstance(text, str) and text:
                                    yield LLMDelta(text=text)
                            elif delta_type == "input_json_delta" and index in tool_blocks:
                                partial = delta.get("partial_json")
                                if isinstance(partial, str):
                                    tool_blocks[index]["parts"].append(partial)
                    elif event_type == "content_block_stop":
                        index = _event_index(payload.get("index"))
                        block = tool_blocks.pop(index, None)
                        if block is not None:
                            yield LLMDelta(
                                tool_call=LLMToolCall(
                                    id=block["id"],
                                    name=block["name"],
                                    arguments=_parse_tool_input(block),
                                )
                            )
                    elif event_type == "message_delta":
                        delta = payload.get("delta")
                        stop_reason = (
                            delta.get("stop_reason") if isinstance(delta, Mapping) else None
                        )
                        mapped = _delta_finish_reason(stop_reason)
                        if mapped is not None and not finish_emitted:
                            finish_emitted = True
                            yield LLMDelta(finish_reason=mapped)  # type: ignore[arg-type]
                    elif event_type == "message_stop":
                        done = True
                event_name = None
                if done:
                    break
                continue
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            if field == "event":
                event_name = value.strip()
            elif field == "data":
                data_lines.append(value.lstrip())

        if not done:
            raise ProviderUnavailable("Anthropic stream ended unexpectedly") from None

    async def close(self) -> None:
        """Nothing is owned here: per-call clients are closed by ``_http``."""
        return None
