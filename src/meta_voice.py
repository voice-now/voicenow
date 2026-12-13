"""Narrow seam to a realtime voice provider plus Meta call control.

This module never imports a provider package at import time. The seam can be
wired by the boot/Coordinator through :func:`register_starter` /
:func:`register_replier`, or resolved lazily from :mod:`src.providers.registry`
when a realtime/LLM provider is bound. Failures are typed results, never an
ImportError in the middle of a webhook.

Two-way WhatsApp Calling audio is not implemented yet: ``calling_status()``
reports the typed "unavailable" reason and call sessions fail closed.

Decision 3A makes the standalone orchestrator
(:mod:`src.orchestrator.whatsapp`) the unified default replier whenever an LLM
provider is configured (``AGENT_ORCHESTRATOR`` unset, i.e. ``auto``), with the
local turn pipeline (:func:`src.pipeline.turn.run_turn`) as the neutral
fallback when the tenant profile cannot be read. An explicit ``pipeline`` (or
its ``elevenlabs`` alias) keeps the local pipeline, and an explicit
``standalone`` forces the orchestrator. The legacy explicit
``register_replier`` seam still wins when wired.

Tests and explicit loopback setups may register a private local transport with
``register_local_call_transport``. That transport is not Meta SDP/WebRTC and
never changes the live-Meta fields; ``calling_status`` keeps the two readiness
states separate.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Mapping

from src.channels.base import ChannelSendResult
from src.channels.registry import get_adapter
from src.contracts.d24 import ChannelInboundEvent, ChannelKind
from src.media.local_call import (
    local_call_status,
    register_local_call_transport,
    reset_local_call_transport,
    run_local_call,
)
from src.providers.base import AgentReply, AudioClip

if TYPE_CHECKING:  # pragma: no cover - hanya untuk anotasi
    from src.providers.llm import LLMMessage
    from src.providers.registry import ProviderRegistry

log = logging.getLogger(__name__)

ConversationStarter = Callable[[str, ChannelInboundEvent], "Awaitable[Any] | Any"]
MessageReplier = Callable[[str, ChannelInboundEvent], "Awaitable[Any] | Any"]

# Alasan bertipe untuk hasil seam (dipakai router/meta_runtime, bukan string bebas).
SeamReason = str


class VoiceUnavailable(RuntimeError):
    """The voice seam is not ready or failed; the caller must not run AI."""


class CallingUnproven(VoiceUnavailable):
    """Transport audio Calling Meta belum terbukti."""


@dataclass(frozen=True, slots=True)
class ConversationStart:
    """Result of opening a provider conversation for one channel event."""

    ok: bool
    conversation_id: str | None = None
    agent_id: str | None = None
    reason: str = "ok"
    detail: str = ""

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "conversation_id": self.conversation_id,
            "agent_id": self.agent_id,
            "reason": self.reason,
            "detail": self.detail,
        }


# AgentReply tinggal di src/providers/base.py sejak Fase 0 Step 2 (tipe netral).
# Diimpor ulang di atas dan tetap diekspor di __all__ agar pemanggil lama aman.


_starter: ConversationStarter | None = None
_replier: MessageReplier | None = None


def register_starter(fn: ConversationStarter | None) -> None:
    """Wire seam percakapan (dipanggil Coordinator/boot, bukan di dalam webhook)."""
    global _starter
    _starter = fn


def register_replier(fn: MessageReplier | None) -> None:
    """Wire seam balasan teks AI (chat)."""
    global _replier
    _replier = fn


def reset_seams() -> None:
    """Kembalikan seam ke lazy-import default (dipakai unit test)."""
    global _starter, _replier
    _starter = None
    _replier = None
    reset_local_call_transport()


def has_registered_replier() -> bool:
    """True bila seam balasan sudah di-wire eksplisit (bisa jadi pendukung audio)."""
    return _replier is not None


def registry_replier(*, system_prompt: str = "", max_tokens: int = 256) -> MessageReplier:
    """Build a ``MessageReplier`` from :class:`ProviderRegistry` (opt-in).

    Without an explicit registration the seam builds a replier from the LLM
    provider registry on first use. Pemasangan eksplisit oleh boot/Coordinator::

        from src.meta_voice import register_replier, registry_replier
        register_replier(registry_replier(system_prompt="..."))

    Provider yang belum dikonfigurasi menghasilkan ``AgentReply`` bertipe
    (``provider_not_configured``), bukan exception di webhook.
    """
    from src.providers.base import (
        ProviderError,
        ProviderNotConfigured,
        ProviderTimeout,
        ProviderUnavailable,
    )
    from src.providers.llm import LLMMessage, LLMRequest
    from src.providers.registry import get_registry

    async def _reply(tenant_id: str, event: ChannelInboundEvent) -> AgentReply:
        if not event.has_text:
            return AgentReply(False, reason="empty_message", detail="there is no text to reply to")
        try:
            provider = get_registry().resolve("llm")
        except ProviderNotConfigured as exc:
            return AgentReply(False, reason="provider_not_configured", detail=str(exc)[:200])
        messages: list[LLMMessage] = []
        if system_prompt:
            messages.append(LLMMessage(role="system", content=system_prompt))
        messages.append(LLMMessage(role="user", content=event.text or ""))
        try:
            response = await provider.complete(
                LLMRequest(messages=messages, max_tokens=max_tokens)
            )
        except ProviderError as exc:
            log.warning("Provider reply failed (%s)", type(exc).__name__)
            if isinstance(exc, ProviderTimeout):
                reason = "provider_timeout"
            elif isinstance(exc, ProviderUnavailable):
                reason = "provider_unavailable"
            else:
                reason = "provider_error"
            return AgentReply(
                False,
                reason=reason,
                detail=type(exc).__name__,
                retryable=reason != "provider_error",
            )
        text = (response.text or "").strip()
        if not text:
            return AgentReply(False, reason="empty_reply", detail="the provider produced no text")
        return AgentReply(True, text=text[:4096])

    return _reply


def registry_turn_replier(
    registry: "ProviderRegistry | None" = None,
    *,
    system_prompt: str = "",
    history: "list[LLMMessage] | None" = None,
    reply_with_voice: bool = False,
) -> MessageReplier:
    """Replier pipeline penuh (STT → LLM → TTS) di atas provider registry.

    Dipakai otomatis oleh :func:`reply_to_message` ketika belum ada replier
    eksplisit dan ``llm`` terkonfigurasi. ``registry`` boleh diinjek untuk test;
    tanpa itu singleton proses dipakai. Provider yang belum siap menghasilkan
    ``AgentReply`` bertipe (bukan exception), dan ``audio`` hanya terisi bila
    inbound berupa voice note (atau ``reply_with_voice``) serta TTS tersedia.
    """

    async def _reply(tenant_id: str, event: ChannelInboundEvent) -> AgentReply:
        from src.pipeline.turn import run_turn
        from src.providers.registry import ProviderRegistry, get_registry
        from src.voice_model_config import effective_voice_note_env, voice_note_configured

        active = registry or get_registry()
        # A saved voice-note row supplies tenant STT/TTS (and an optional custom
        # LLM) for audio messages. Operator-managed env still wins inside the
        # helper; text-only messages keep the process registry untouched.
        if (
            registry is None
            and (reply_with_voice or not event.has_text)
            and voice_note_configured(tenant_id)
        ):
            active = ProviderRegistry(environ=effective_voice_note_env(tenant_id))
        result = await run_turn(
            tenant_id,
            event,
            registry=active,
            system_prompt=system_prompt,
            history=history,
            reply_with_voice=reply_with_voice,
        )
        if not result.ok:
            return AgentReply(
                False,
                reason=result.reason or "agent_error",
                detail=result.detail,
                retryable=result.retryable,
            )
        return AgentReply(True, text=result.text, audio=result.audio)

    return _reply


def standalone_replier() -> MessageReplier:
    """``MessageReplier`` backed by the standalone orchestrator (``src.orchestrator.whatsapp``).

    Used automatically by :func:`reply_to_message` in the default ``auto`` mode
    whenever an LLM provider is configured (and by explicit ``standalone``);
    boot may also register it through :func:`register_replier`. Its result can
    carry ``audio`` (a voice note). When the tenant profile cannot be read the
    orchestrator falls back to the neutral turn pipeline in ``auto`` mode, so a
    minimal/zero-DB install keeps answering.
    """

    async def _reply(tenant_id: str, event: ChannelInboundEvent) -> AgentReply:
        from src.orchestrator.whatsapp import TEXT_BUDGET_S, VOICE_BUDGET_S, reply

        budget = TEXT_BUDGET_S if event.has_text else VOICE_BUDGET_S
        try:
            async with asyncio.timeout(budget):
                return await reply(tenant_id, event)
        except TimeoutError:
            log.warning("standalone reply exceeded %.0fs budget", budget)
            return AgentReply(
                False, reason="orchestrator_timeout", detail=f"> {budget:.0f}s", retryable=True
            )

    return _reply


# ---------------------------------------------------------------------------
# Provider registry resolution (no vendor package import)
# ---------------------------------------------------------------------------


def _resolve_starter() -> ConversationStarter | None:
    """Registered start function, else a bound realtime provider's ``start_conversation``."""
    if _starter is not None:
        return _starter
    try:
        from src.providers.registry import get_registry

        provider = get_registry().resolve_or_none("realtime")
    except Exception:  # noqa: BLE001 - provider layer is optional
        return None
    candidate = getattr(provider, "start_conversation", None)
    return candidate if callable(candidate) else None


def _resolve_replier() -> MessageReplier | None:
    """Registered replier → orchestrator (auto/standalone) → the turn pipeline.

    With ``AGENT_ORCHESTRATOR`` unset (``auto``) an LLM provider selects the
    orchestrator; an explicit ``pipeline`` keeps :func:`registry_turn_replier`,
    and without any LLM provider there is no replier (typed handoff).
    """
    if _replier is not None:
        return _replier
    from src.orchestrator.whatsapp import standalone_active

    if standalone_active():
        return standalone_replier()
    try:
        from src.providers.registry import get_registry

        if get_registry().resolve_or_none("llm") is None:
            return None
    except Exception:  # noqa: BLE001
        return None
    # Built lazily per call so later registry bindings are honoured.
    return registry_turn_replier()


def seam_status() -> dict[str, Any]:
    """Seam summary for /health or the Integrations page (no keys leaked)."""
    return {
        "conversation_starter": bool(_resolve_starter()),
        "message_replier": bool(_resolve_replier()),
        "calling": calling_status(),
    }


async def _call(fn: Callable[..., Any], *args: Any) -> Any:
    result = fn(*args)
    if asyncio.iscoroutine(result) or isinstance(result, asyncio.Future):
        return await result
    return result


def _normalize_start(result: Any) -> ConversationStart:
    """Terima dict/objek dari seam; bentuk tak dikenal = gagal bertipe."""
    data: Mapping[str, Any] | None = None
    if isinstance(result, Mapping):
        data = result
    else:
        for attr in ("to_payload", "model_dump"):
            method = getattr(result, attr, None)
            if callable(method):
                try:
                    produced = method()
                except Exception:  # noqa: BLE001
                    produced = None
                if isinstance(produced, Mapping):
                    data = produced
                    break
    if not data:
        return ConversationStart(False, reason="seam_invalid", detail="unknown seam result shape")
    conversation_id = data.get("conversation_id") or data.get("id")
    ok = bool(data.get("ok", conversation_id is not None))
    return ConversationStart(
        ok=ok,
        conversation_id=str(conversation_id) if conversation_id else None,
        agent_id=str(data["agent_id"]) if data.get("agent_id") else None,
        reason=str(data.get("reason") or ("ok" if ok else "agent_error")),
        detail=str(data.get("detail") or ""),
    )


# ---------------------------------------------------------------------------
# Call control
# ---------------------------------------------------------------------------


def calls_enabled() -> bool:
    """Calling API Meta diaktifkan eksplisit? (default mati — belum terbukti)."""
    from src.channels.whatsapp_meta import calls_enabled as _enabled

    return _enabled()


def calling_status() -> dict[str, Any]:
    """Status media runtime dan observasi kelayakan Meta terakhir yang tercatat."""
    enabled = calls_enabled()
    return {
        "enabled_by_env": enabled,
        "proven": False,
        "reason": "media_bridge_unavailable",
        "blocked_error": {"code": 138015, "subcode": 2593145},
        "blocked_error_observed_at": "2026-11-28",
        "media_bridge": "not_implemented",
        "note": "Voice Now belum dapat membuka audio dua arah dari WhatsApp Calling.",
        "local_loopback": local_call_status(),
        "live_meta": {
            "enabled_by_env": enabled,
            "proven": False,
            "ready": False,
            "media_bridge": "not_implemented",
            "blocker": "webrtc_transport_unavailable",
        },
    }


async def start_conversation(
    tenant_id: str,
    event: ChannelInboundEvent,
    *,
    channel: ChannelKind | None = None,
) -> ConversationStart:
    """Open a provider conversation for one event (message or call).

    Failure is a typed :class:`ConversationStart` with ``seam_unavailable``; the
    caller (meta_runtime) treats it as "AI did not run" and still stores the
    message in the Human Inbox.
    """
    starter = _resolve_starter()
    if starter is None:
        return ConversationStart(
            False,
            reason="seam_unavailable",
            detail="voice seam is not wired (register_starter)",
        )
    if channel is not None and str(channel) != event.channel:
        return ConversationStart(False, reason="channel_mismatch", detail="the event channel does not match")
    try:
        return _normalize_start(await _call(starter, tenant_id, event))
    except Exception as exc:  # noqa: BLE001 — seam pihak lain tidak boleh memutus webhook
        log.warning("provider conversation start failed (%s)", type(exc).__name__)
        return ConversationStart(False, reason="agent_error", detail=type(exc).__name__)


async def reply_to_message(tenant_id: str, event: ChannelInboundEvent) -> AgentReply:
    """Ask the agent for one text reply (feeds Human Inbox/AI reply)."""
    replier = _resolve_replier()
    if replier is None:
        return AgentReply(
            False, reason="seam_unavailable", detail="reply seam is not wired"
        )
    try:
        result = await _call(replier, tenant_id, event)
    except Exception as exc:  # noqa: BLE001
        log.warning("provider reply failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="agent_error", detail=type(exc).__name__)
    data: Mapping[str, Any] | None = None
    if isinstance(result, Mapping):
        data = result
    elif isinstance(result, str):
        data = {"text": result}
    else:
        for attr in ("to_payload", "model_dump"):
            method = getattr(result, attr, None)
            if callable(method):
                try:
                    produced = method()
                except Exception:  # noqa: BLE001
                    produced = None
                if isinstance(produced, Mapping):
                    data = produced
                    break
    if not data:
        return AgentReply(False, reason="seam_invalid", detail="unknown seam reply shape")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        return AgentReply(
            False,
            conversation_id=str(data["conversation_id"]) if data.get("conversation_id") else None,
            reason=str(data.get("reason") or "empty_reply"),
            detail="the agent produced no text",
            # `retryable` is not part of the JSON payload, so read it off the
            # typed reply object (slow/unreachable provider) when present.
            retryable=bool(getattr(result, "retryable", False)),
        )
    reply = AgentReply(
        True,
        text=text.strip()[:4096],
        conversation_id=str(data["conversation_id"]) if data.get("conversation_id") else None,
        booking_offer=getattr(result, "booking_offer", None),  # only from a typed AgentReply
    )
    # Audio and the post-send handoff only exist on the result object (bytes never
    # travel through the JSON payload). A plain-dict replier may still return
    # ``audio`` directly, as the legacy seam did.
    audio = getattr(result, "audio", None)
    if not isinstance(audio, AudioClip):
        candidate = data.get("audio")
        audio = candidate if isinstance(candidate, AudioClip) else None
    handoff_reason = getattr(result, "handoff_reason", None)
    if audio is None and not handoff_reason:
        return reply
    from src.orchestrator.whatsapp import as_voice_reply

    return as_voice_reply(reply, audio=audio, handoff_reason=handoff_reason)


async def start_call_conversation(
    tenant_id: str, event: ChannelInboundEvent
) -> ConversationStart:
    """Khusus ``call_started``: fail-closed sampai Calling API terbukti.

    The actual local-loopback bridge is invoked by the call-event seam; this
    placeholder never handles live Meta audio.
    """
    if event.kind != "call_started":
        return ConversationStart(False, reason="not_a_call", detail="event is not an inbound call")
    return ConversationStart(False, reason="calling_unproven", detail=calling_status()["reason"])


# ---------------------------------------------------------------------------
# Kendali panggilan Meta (accept/terminate) lewat adapter kanal
# ---------------------------------------------------------------------------


async def _binding(tenant_id: str) -> Mapping[str, Any] | None:
    from src.meta_channel import binding_for_tenant

    try:
        return binding_for_tenant(tenant_id)
    except Exception:  # noqa: BLE001 — binding tak terbaca = panggilan tidak dilayani
        return None


async def answer_call(
    tenant_id: str,
    call_id: str,
    *,
    sdp_answer: str | None = None,
    action: str = "accept",
) -> ChannelSendResult:
    """Jawab/tolak panggilan masuk memakai adapter WhatsApp (fail-closed)."""
    if action in ("accept", "pre_accept"):
        return ChannelSendResult.not_enabled(calling_status()["reason"])
    binding = await _binding(tenant_id)
    if binding is None:
        return ChannelSendResult.not_enabled("binding WhatsApp belum tersedia")
    return await get_adapter("whatsapp").answer_call(  # type: ignore[arg-type]
        binding, call_id, sdp_answer=sdp_answer, action=action  # type: ignore[arg-type]
    )


async def end_call(tenant_id: str, call_id: str, *, duration_seconds: int | None = None) -> ChannelSendResult:
    """Akhiri panggilan (terminate). Tidak melempar; hasilnya bertipe."""
    binding = await _binding(tenant_id)
    if binding is None:
        return ChannelSendResult.not_enabled("binding WhatsApp belum tersedia")
    return await get_adapter("whatsapp").end_call(  # type: ignore[arg-type]
        binding, call_id, duration_seconds=duration_seconds
    )


__all__ = [
    "AgentReply",
    "CallingUnproven",
    "ConversationStart",
    "VoiceUnavailable",
    "answer_call",
    "calling_status",
    "calls_enabled",
    "end_call",
    "has_registered_replier",
    "local_call_status",
    "register_local_call_transport",
    "register_replier",
    "register_starter",
    "reset_local_call_transport",
    "registry_replier",
    "registry_turn_replier",
    "reply_to_message",
    "reset_seams",
    "run_local_call",
    "seam_status",
    "standalone_replier",
    "start_call_conversation",
    "start_conversation",
]
