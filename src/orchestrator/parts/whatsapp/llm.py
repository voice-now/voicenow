"""Bounded tool-calling loop and the typed model answer.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

import src.orchestrator.whatsapp as _facade  # late-bound patch seam
from src.providers.base import AgentReply, ProviderError, ProviderNotConfigured
from src.providers.llm import LLMMessage, LLMRequest
from src.providers.registry import ProviderRegistry

from src.orchestrator.parts.whatsapp.contracts import TenantProfile, VoiceAgentReply
from src.orchestrator.parts.whatsapp.settings import (
    LLM_TURNS,
    MAX_REPLY_CHARS,
    MAX_TOOL_RESULT_CHARS,
    MAX_TOOL_ROUNDS,
    log,
)


async def _complete(
    llm: Any, prompt: str, turns: list[dict[str, str]], tool: Callable[..., Awaitable[dict]]
) -> tuple[str, list[str]]:
    """Bounded tool-calling loop. The last round forces a text answer."""
    messages = [LLMMessage(role="system", content=prompt)] + [
        LLMMessage(role=turn["role"], content=turn["content"]) for turn in turns[-LLM_TURNS:]  # type: ignore[arg-type]
    ]
    specs = _facade.tool_specs()
    wrote: list[str] = []
    for round_no in range(MAX_TOOL_ROUNDS + 1):
        last = round_no == MAX_TOOL_ROUNDS
        response = await llm.complete(
            LLMRequest(messages=messages, tools=specs, tool_choice="none" if last else "auto", max_tokens=400)
        )
        if last or not response.tool_calls:
            return (response.text or "").strip(), wrote
        messages.append(LLMMessage(role="assistant", content=response.text or None, tool_calls=list(response.tool_calls)))
        for call in response.tool_calls:
            result = await tool(call.name, call.arguments)
            if call.name in ("create_ticket", "escalate") and result.get("ok"):
                wrote.append(call.name)
            messages.append(
                LLMMessage(
                    role="tool",
                    tool_call_id=call.id or None,
                    name=call.name,
                    content=json.dumps(result, ensure_ascii=False, default=str)[:MAX_TOOL_RESULT_CHARS],
                )
            )
    return "", wrote  # pragma: no cover - the loop always returns on the last round


async def _model_answer(
    registry: ProviderRegistry,
    profile: TenantProfile,
    turns: list[dict[str, str]],
    tool: Callable[..., Awaitable[dict]],
    node_prompt: str = "",
) -> tuple[str, list[str]] | AgentReply:
    """Model answer plus the write tools it used; provider failures stay typed."""
    try:
        llm = registry.resolve("llm")
    except ProviderNotConfigured as exc:
        return AgentReply(False, reason="provider_not_configured", detail=str(exc)[:200])
    try:
        answer, wrote = await _facade._complete(
            llm, _facade.system_prompt(profile, node_prompt=node_prompt), turns, tool
        )
    except ProviderError as exc:
        log.warning("chat completion failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="provider_error", detail=type(exc).__name__)
    if not answer:
        return AgentReply(False, reason="empty_reply", detail="provider produced no text")
    return answer, wrote


def _model_answer_reply(answer: str, wrote: list[str]) -> VoiceAgentReply:
    """A recorded request is a staff decision; chat ownership moves after the reply is sent."""
    handoff = "escalated" if "escalate" in wrote else "needs_staff_decision" if wrote else None
    return VoiceAgentReply(True, text=answer[:MAX_REPLY_CHARS], handoff_reason=handoff)
