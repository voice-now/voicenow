"""Inbound guards, turn assembly and the single ``reply`` entry point.

Part of ``src/orchestrator/whatsapp.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.providers.base import AgentReply
from src.providers.registry import ProviderRegistry, get_registry

from src.orchestrator.whatsapp import (
    BookingHook,
    HistoryReader,
    MediaFetcher,
    ProfileLoader,
    TenantProfile,
    ToolExecutor,
    _apply_flow,
    _finish,
    _flow_step,
    _model_answer,
    _model_answer_reply,
    _transcribe,
    booking_lookup,
    chat_call_id,
    execute_tool,
    fetch_media,
    history_turns,
    load_profile,
    log,
    read_history,
    run_tool,
)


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
        return await asyncio.to_thread(loader or load_profile, tenant_id)
    except Exception as exc:
        log.warning("tenant profile unavailable (%s)", type(exc).__name__)
        return AgentReply(False, reason="profile_unavailable", detail=type(exc).__name__)


async def _booking_offer(
    hook: BookingHook | None, tenant_id: str, conversation: str, event: ChannelInboundEvent, text: str
) -> AgentReply | None:
    """Existing reservation/booking offer for a transcript; failures stay soft.

    Text messages already went through ``booking_reply`` in ``meta_runtime``;
    a transcript has not, so only the voice-note path calls this.
    """
    try:
        return await asyncio.to_thread(
            hook or booking_lookup, tenant_id, conversation, dataclasses.replace(event, text=text)
        )
    except Exception as exc:
        log.warning("booking lookup unavailable (%s)", type(exc).__name__)
        return None


async def _conversation_turns(
    tenant_id: str, event: ChannelInboundEvent, text: str, conversation: str, reader: HistoryReader | None
) -> tuple[list[dict[str, str]], list[dict[str, str]], str]:
    """Model turns, the staff-epoch turns and the ticket key for this conversation."""
    rows, generation = await asyncio.to_thread(reader or read_history, tenant_id, conversation)
    turns = history_turns(rows, text, exclude_event_id=event.event_id)
    epoch = history_turns(rows, text, exclude_event_id=event.event_id, epoch_only=True)
    return turns, epoch, chat_call_id(tenant_id, conversation, generation)


def _turn_tool(
    tenant_id: str, call_id: str, profile: TenantProfile, executor: ToolExecutor | None, text: str
) -> Callable[[str, Mapping[str, Any] | None], Awaitable[dict[str, Any]]]:
    """Tool runner bound to this turn's server context and request text."""

    async def tool(name: str, args: Mapping[str, Any] | None) -> dict[str, Any]:
        return await run_tool(
            name, args, tenant_id=tenant_id, call_id=call_id, vertical=profile.vertical,
            executor=executor or execute_tool, request_text=text,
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
    inbound = _inbound_message(tenant_id, event)
    if isinstance(inbound, AgentReply):
        return inbound
    text, audio_ref = inbound
    registry = registry or get_registry()
    profile = await _tenant_profile(tenant_id, profile_loader)
    if isinstance(profile, AgentReply):
        return profile
    from src.meta_runtime import conversation_for

    conversation = conversation_for(event.sender, channel=event.channel)
    voice_in = not text
    if voice_in:
        heard = await _transcribe(registry, tenant_id, audio_ref, profile, media_fetcher or fetch_media)  # type: ignore[arg-type]
        if isinstance(heard, AgentReply):
            return heard
        text = heard
        booked = await _booking_offer(booking, tenant_id, conversation, event, text)
        if booked is not None:
            return await _finish(registry, booked, profile, voice_in)
    turns, epoch, call_id = await _conversation_turns(tenant_id, event, text, conversation, history_reader)
    tool = _turn_tool(tenant_id, call_id, profile, tool_executor, text)
    step = _flow_step(profile, epoch, conversation_id=conversation)
    flow_reply = await _apply_flow(step, profile, tool)
    if flow_reply is not None:
        return await _finish(registry, flow_reply, profile, voice_in)
    # A graph ``prompt_agent`` node with no model reports the prompt it wanted;
    # it belongs to this turn's instructions only.
    node_prompt = str(getattr(step, "node_prompt", "") or "")
    answered = await _model_answer(
        registry, profile, turns, tool, node_prompt=node_prompt
    )
    if isinstance(answered, AgentReply):
        return answered
    return await _finish(registry, _model_answer_reply(*answered), profile, voice_in)
