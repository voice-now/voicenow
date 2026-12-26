"""Inbound guards, turn assembly and the single ``reply`` entry point.

Imported by ``src.orchestrator.whatsapp``; see the package docstring of
``src.orchestrator.parts.whatsapp``.
"""
from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import src.orchestrator.whatsapp as _facade  # late-bound patch seam
from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.providers.base import AgentReply
from src.providers.registry import ProviderRegistry, get_registry

from src.orchestrator.parts.whatsapp.contracts import (
    BookingHook,
    HistoryReader,
    MediaFetcher,
    ProfileLoader,
    TenantProfile,
    ToolExecutor,
)
from src.orchestrator.parts.whatsapp.settings import log


# ---------------------------------------------------------------------------
# Turn stages — one responsibility each; ``reply`` only orders them
# ---------------------------------------------------------------------------


def _inbound_message(tenant_id: str, event: ChannelInboundEvent) -> tuple[str, MediaRef | None] | AgentReply:
    """Guard and normalise the inbound event: its text and audio reference.

    Rejections stay typed and happen before the tenant profile is read, exactly
    as they did when this logic sat at the top of :func:`reply`.
    """
    if event.tenant_id != tenant_id or event.kind != "message":
        return AgentReply(False, reason="chat_input_invalid", detail="event is not a message for this tenant")
    text = (event.text or "").strip()
    audio_ref = next((m for m in event.media if m.kind == "audio"), None)
    if not text and audio_ref is None:
        return AgentReply(False, reason="empty_message", detail="no text or voice note")
    return text, audio_ref


async def _tenant_profile(tenant_id: str, loader: ProfileLoader | None) -> TenantProfile | AgentReply:
    """Tenant profile from the (injectable) loader; unreadable becomes a typed failure."""
    try:
        return await asyncio.to_thread(loader or _facade.load_profile, tenant_id)
    except Exception as exc:
        log.warning("tenant profile unavailable (%s)", type(exc).__name__)
        return AgentReply(False, reason="profile_unavailable", detail=type(exc).__name__)


async def _pipeline_fallback(
    registry: ProviderRegistry, tenant_id: str, event: ChannelInboundEvent
) -> AgentReply:
    """Neutral turn pipeline when this deployment has no readable tenant profile.

    Decision 3A: ``auto`` is the default turn engine, so a minimal/zero-DB
    install (or a fresh tenant with no row yet) still answers with the neutral
    STT → LLM → TTS pipeline instead of failing closed. A strict
    ``AGENT_ORCHESTRATOR=standalone`` skips this path and keeps the typed
    ``profile_unavailable`` handoff.
    """
    from src.pipeline.turn import run_turn

    try:
        result = await run_turn(tenant_id, event, registry=registry)
    except Exception as exc:  # noqa: BLE001 — fallback failures are still typed
        log.warning("fallback turn pipeline failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="agent_error", detail=type(exc).__name__)
    if not result.ok:
        return AgentReply(
            False,
            reason=result.reason or "agent_error",
            detail=result.detail,
            retryable=result.retryable,
        )
    return AgentReply(True, text=result.text, audio=result.audio)


async def _booking_offer(
    hook: BookingHook | None, tenant_id: str, conversation: str, event: ChannelInboundEvent, text: str
) -> AgentReply | None:
    """Existing reservation/booking offer for a transcript; failures stay soft.

    Text messages already went through ``booking_reply`` in ``meta_runtime``;
    a transcript has not, so only the voice-note path calls this.
    """
    try:
        return await asyncio.to_thread(
            hook or _facade.booking_lookup, tenant_id, conversation, dataclasses.replace(event, text=text)
        )
    except Exception as exc:
        log.warning("booking lookup unavailable (%s)", type(exc).__name__)
        return None


async def _conversation_turns(
    tenant_id: str, event: ChannelInboundEvent, text: str, conversation: str, reader: HistoryReader | None
) -> tuple[list[dict[str, str]], list[dict[str, str]], str]:
    """Model turns, the staff-epoch turns and the ticket key for this conversation."""
    if reader is None:
        if event.channel == "whatsapp":
            rows, generation = await asyncio.to_thread(
                _facade.read_history, tenant_id, conversation
            )
        else:
            rows, generation = await asyncio.to_thread(
                _facade.read_history, tenant_id, conversation, channel=event.channel
            )
    else:
        rows, generation = await asyncio.to_thread(reader, tenant_id, conversation)
    turns = _facade.history_turns(rows, text, exclude_event_id=event.event_id)
    epoch = _facade.history_turns(rows, text, exclude_event_id=event.event_id, epoch_only=True)
    return turns, epoch, _facade.chat_call_id(tenant_id, conversation, generation)


def _turn_tool(
    tenant_id: str, call_id: str, profile: TenantProfile, executor: ToolExecutor | None, text: str
) -> Callable[[str, Mapping[str, Any] | None], Awaitable[dict[str, Any]]]:
    """Tool runner bound to this turn's server context and request text."""

    async def tool(name: str, args: Mapping[str, Any] | None) -> dict[str, Any]:
        return await _facade.run_tool(
            name, args, tenant_id=tenant_id, call_id=call_id, vertical=profile.vertical,
            executor=executor or _facade.execute_tool, request_text=text,
        )

    return tool


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def reply(
    tenant_id: str,
    event: ChannelInboundEvent,
    *,
    registry: ProviderRegistry | None = None,
    profile_loader: ProfileLoader | None = None,
    history_reader: HistoryReader | None = None,
    media_fetcher: MediaFetcher | None = None,
    tool_executor: ToolExecutor | None = None,
    booking: BookingHook | None = None,
) -> AgentReply:
    """Agent reply for one WhatsApp message/voice note. Typed failures never raise."""
    inbound = _facade._inbound_message(tenant_id, event)
    if isinstance(inbound, AgentReply):
        return inbound
    text, audio_ref = inbound
    registry = registry or get_registry()
    profile = await _facade._tenant_profile(tenant_id, profile_loader)
    if isinstance(profile, AgentReply):
        # Decision 3A: default `auto` mode degrades to the neutral pipeline when
        # this deployment has no readable tenant profile; strict `standalone`
        # keeps the typed fail-closed handoff.
        if profile.reason == "profile_unavailable" and _facade.orchestrator_mode() == "auto":
            return await _pipeline_fallback(registry, tenant_id, event)
        return profile
    from src.meta_runtime import conversation_for_event

    conversation = conversation_for_event(event)
    voice_in = not text
    if voice_in:
        heard = await _facade._transcribe(registry, tenant_id, audio_ref, profile, media_fetcher or _facade.fetch_media)  # type: ignore[arg-type]
        if isinstance(heard, AgentReply):
            return heard
        text = heard
        booked = await _facade._booking_offer(booking, tenant_id, conversation, event, text)
        if booked is not None:
            return await _facade._finish(registry, booked, profile, voice_in)
    turns, epoch, call_id = await _facade._conversation_turns(tenant_id, event, text, conversation, history_reader)
    tool = _turn_tool(tenant_id, call_id, profile, tool_executor, text)
    step = _facade._flow_step(profile, epoch, conversation_id=conversation)
    flow_reply = await _facade._apply_flow(step, profile, tool)
    if flow_reply is not None:
        return await _facade._finish(registry, flow_reply, profile, voice_in)
    # A graph ``prompt_agent`` node with no model reports the prompt it wanted;
    # it belongs to this turn's instructions only.
    node_prompt = str(getattr(step, "node_prompt", "") or "")
    answered = await _facade._model_answer(
        registry, profile, turns, tool, node_prompt=node_prompt
    )
    if isinstance(answered, AgentReply):
        return answered
    return await _facade._finish(registry, _facade._model_answer_reply(*answered), profile, voice_in)
