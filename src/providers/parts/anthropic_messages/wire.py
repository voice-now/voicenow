"""Wire format: request/response mapping, status mapping and bounded SSE.

Part of :mod:`src.providers.anthropic_messages`; imported by the facade.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import httpx

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
    Usage,
)
from src.providers.llm import LLMMessage, LLMRequest, LLMResponse, LLMToolCall

from src.providers.parts.anthropic_messages.settings import (
    ADAPTER_NAME,
    MAX_BODY_BYTES,
    MAX_TIMEOUT_S,
    AnthropicMessagesConfig,
)

_FINISH_REASONS: dict[str, str] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "refusal": "content_filter",
    "model_context_window_exceeded": "length",
}
# ``pause_turn`` is not representable in LLMDelta.finish_reason. It is kept raw
# on the non-streaming LLMResponse and omitted from a streamed delta; callers
# that need the Anthropic-specific "continue the turn" signal must not infer it
# from this adapter's streaming finish_reason.

# Fixed messages only. The upstream error `type` is untrusted input and is
# never interpolated into an exception, so an unknown value cannot inject a
# URL, header or arbitrary text into an outward report.
_STREAM_ERRORS: dict[str, tuple[type[ProviderError], str]] = {
    "authentication_error": (ProviderAuthError, "Anthropic stream authentication failed"),
    "permission_error": (ProviderAuthError, "Anthropic stream permission denied"),
    "rate_limit_error": (ProviderRateLimited, "Anthropic stream rate limited"),
    "overloaded_error": (ProviderUnavailable, "Anthropic stream overloaded"),
    "api_error": (ProviderUnavailable, "Anthropic stream upstream error"),
    "timeout_error": (ProviderTimeout, "Anthropic stream timed out"),
    "invalid_request_error": (ProviderError, "Anthropic stream request was rejected"),
    "not_found_error": (ProviderError, "Anthropic stream resource was not found"),
    "request_too_large": (ProviderError, "Anthropic stream request was too large"),
}


def _read_timeout(req: LLMRequest, config: AnthropicMessagesConfig) -> httpx.Timeout:
    total = config.read_timeout_s if req.timeout_s is None else float(req.timeout_s)
    return httpx.Timeout(min(max(total, 0.1), MAX_TIMEOUT_S), connect=config.connect_timeout_s)


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers.get("retry-after", ""))
    except (TypeError, ValueError):
        return None


def _raise_for_status(response: httpx.Response) -> None:
    """Map HTTP status only; never include the upstream body, headers or URL."""
    if response.history:
        # A caller-supplied client could follow redirects; refuse the result
        # rather than silently accepting a body from a different host.
        raise ProviderError("Anthropic redirect refused")
    code = response.status_code
    if 200 <= code < 300:
        return
    if 300 <= code < 400:
        raise ProviderError(f"Anthropic redirect refused (HTTP {code})")
    if code in (401, 403):
        raise ProviderAuthError(f"Anthropic rejected the credential (HTTP {code})")
    if code == 429:
        raise ProviderRateLimited(
            "Anthropic rate limited (HTTP 429)", retry_after_s=_retry_after(response)
        )
    if code in (408, 504):
        raise ProviderTimeout(f"Anthropic timeout (HTTP {code})")
    if code == 529 or code >= 500:
        raise ProviderUnavailable(f"Anthropic upstream HTTP {code}")
    raise ProviderError(f"Anthropic request failed (HTTP {code})")


async def _read_limited(response: httpx.Response) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        if total + len(chunk) > MAX_BODY_BYTES:
            raise ProviderError("Anthropic response exceeded the size limit")
        total += len(chunk)
        chunks.append(chunk)
    return b"".join(chunks)


def _int(value: object) -> int:
    try:
        return max(0, int(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _usage(payload: object) -> Usage:
    if not isinstance(payload, Mapping):
        return Usage()
    return Usage(
        input_tokens=_int(payload.get("input_tokens")),
        output_tokens=_int(payload.get("output_tokens")),
    )


def _finish_reason(value: object) -> str:
    if isinstance(value, str):
        mapped = _FINISH_REASONS.get(value)
        if mapped is not None:
            return mapped
        if value:
            return value
    return "stop"


def _delta_finish_reason(value: object) -> str | None:
    if isinstance(value, str):
        return _FINISH_REASONS.get(value)
    return None


def _tool_choice(choice: str) -> dict[str, str]:
    if choice == "required":
        return {"type": "any"}
    if choice == "none":
        return {"type": "none"}
    return {"type": "auto"}


def _text_of(message: LLMMessage) -> str:
    return message.content.strip() if isinstance(message.content, str) else ""


def _map_messages(messages: Sequence[LLMMessage]) -> list[dict[str, Any]]:
    """Map internal messages to Anthropic content blocks.

    ``system`` turns become the top-level parameter (handled by the caller).
    ``tool`` turns become ``tool_result`` blocks in a ``user`` turn; consecutive
    tool results are grouped so one assistant tool-use turn gets one answer.
    """
    out: list[dict[str, Any]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        if message.role == "system":
            index += 1
            continue
        if message.role == "tool":
            blocks: list[dict[str, Any]] = []
            while index < len(messages) and messages[index].role == "tool":
                tool_message = messages[index]
                blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_message.tool_call_id or "",
                        "content": tool_message.content or "",
                    }
                )
                index += 1
            out.append({"role": "user", "content": blocks})
            continue
        if message.role == "assistant":
            blocks = []
            text = _text_of(message)
            if text:
                blocks.append({"type": "text", "text": text})
            for call in message.tool_calls:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call.id,
                        "name": call.name,
                        "input": dict(call.arguments),
                    }
                )
            if blocks:
                out.append({"role": "assistant", "content": blocks})
            index += 1
            continue
        out.append({"role": "user", "content": message.content or ""})
        index += 1
    return out


def _payload(
    req: LLMRequest, config: AnthropicMessagesConfig, *, stream: bool
) -> dict[str, Any]:
    system_parts = [
        _text_of(message)
        for message in req.messages
        if message.role == "system" and _text_of(message)
    ]
    body: dict[str, Any] = {
        "model": req.model or config.model,
        "max_tokens": max(1, int(req.max_tokens)),
        "messages": _map_messages(req.messages),
        "stream": stream,
    }
    if system_parts:
        body["system"] = "\n\n".join(system_parts)
    if req.tools:
        body["tools"] = [
            {
                "name": tool.name,
                **({"description": tool.description} if tool.description else {}),
                "input_schema": tool.parameters,
            }
            for tool in req.tools
        ]
        body["tool_choice"] = _tool_choice(req.tool_choice)
    if req.stop:
        body["stop_sequences"] = list(req.stop)
    # 2026-10-21 removed temperature/top_p/top_k; deliberately never sent.
    return body


def _response_from_message(
    data: object, req: LLMRequest, config: AnthropicMessagesConfig
) -> LLMResponse:
    if not isinstance(data, Mapping):
        raise ProviderError("Anthropic response was not a JSON object")
    content = data.get("content")
    if content is None:
        content = []
    if not isinstance(content, list):
        raise ProviderError("Anthropic response content was not a list")

    texts: list[str] = []
    tool_calls: list[LLMToolCall] = []
    for block in content:
        if not isinstance(block, Mapping):
            continue
        block_type = block.get("type")
        if block_type == "text":
            text = block.get("text")
            if isinstance(text, str):
                texts.append(text)
            continue
        if block_type == "tool_use":
            arguments = block.get("input") or {}
            if not isinstance(arguments, Mapping):
                raise ProviderError("Anthropic tool_use input was not an object")
            tool_calls.append(
                LLMToolCall(
                    id=str(block.get("id") or ""),
                    name=str(block.get("name") or ""),
                    arguments=dict(arguments),
                )
            )

    model = data.get("model")
    if not isinstance(model, str) or not model:
        model = req.model or config.model
    return LLMResponse(
        text="".join(texts),
        tool_calls=tool_calls,
        finish_reason=_finish_reason(data.get("stop_reason")),
        usage=_usage(data.get("usage")),
        provider=ADAPTER_NAME,
        model=model,
    )


def _sse_payload(data: str) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except (ValueError, TypeError, UnicodeDecodeError):
        raise ProviderError("Anthropic stream was not valid JSON") from None
    if not isinstance(value, Mapping):
        raise ProviderError("Anthropic stream event was not a JSON object")
    return dict(value)


def _event_index(value: object) -> int:
    if value is None:
        return 0
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ProviderError("Anthropic stream event index was invalid") from None


def _stream_error(payload: Mapping[str, Any]) -> ProviderError:
    error = payload.get("error")
    error_type = error.get("type") if isinstance(error, Mapping) else None
    entry = _STREAM_ERRORS.get(str(error_type or ""))
    if entry is None:
        return ProviderError("Anthropic stream error")
    error_class, message = entry
    return error_class(message)


def _parse_tool_input(block: Mapping[str, Any]) -> dict[str, Any]:
    parts = "".join(str(part) for part in block.get("parts") or [])
    if parts.strip():
        try:
            parsed = json.loads(parts)
        except ValueError:
            raise ProviderError("Anthropic tool input was not valid JSON") from None
        if not isinstance(parsed, dict):
            raise ProviderError("Anthropic tool input was not a JSON object")
        return parsed
    initial = block.get("input")
    return dict(initial) if isinstance(initial, Mapping) else {}


def _decode_line(raw: bytes) -> str:
    try:
        return raw.rstrip(b"\r").decode("utf-8")
    except UnicodeDecodeError:
        raise ProviderError("Anthropic stream was not valid UTF-8") from None


async def _bounded_lines(response: httpx.Response) -> AsyncIterator[str]:
    """Yield SSE lines without letting ``aiter_lines`` buffer an unbounded frame.

    Bytes are accumulated only up to :data:`MAX_BODY_BYTES` *before* extending
    the buffer, so a large chunk with no newline is refused before it is copied
    or parsed. The normal split/multiline framing is unchanged.
    """
    buffer = bytearray()
    total = 0
    async for chunk in response.aiter_bytes():
        if not isinstance(chunk, (bytes, bytearray)):
            raise ProviderError("Anthropic stream produced a non-byte chunk")
        if total + len(chunk) > MAX_BODY_BYTES:
            raise ProviderError("Anthropic response exceeded the size limit")
        total += len(chunk)
        buffer.extend(chunk)
        while True:
            index = buffer.find(b"\n")
            if index < 0:
                break
            raw = bytes(buffer[:index])
            del buffer[: index + 1]
            yield _decode_line(raw)
    if buffer:
        yield _decode_line(bytes(buffer))
