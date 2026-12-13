"""Wire format: SSE chunks, message/tool payloads, HTTP status mapping and timeouts.

Imported by ``src.providers.openai_compat``; see the package docstring of
``src.providers.parts.openai_compat``.
"""
from __future__ import annotations

import json
import sys
from typing import Any

import httpx

from src.providers.base import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimited,
    ProviderTimeout,
    ProviderUnavailable,
)
from src.providers.llm import LLMMessage, LLMRequest, LLMToolSpec

from src.providers.parts.openai_compat.settings import OpenAICompatConfig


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
