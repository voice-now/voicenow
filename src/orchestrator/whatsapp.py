"""Standalone WhatsApp chat & voice-note orchestrator (post-ElevenLabs parity).

One turn: (voice note → STT) → tenant profile → published Flow → LLM with
tenant-scoped tools (max :data:`MAX_TOOL_ROUNDS` rounds) → (optional TTS).
All vendor AI I/O goes through :mod:`src.providers.registry`; Graph traffic goes
through :mod:`src.channels.whatsapp_meta`.

Mode is read per call from ``AGENT_ORCHESTRATOR``:

* ``pipeline`` (default, and for unknown values): the deployment's default
  seam — in this repository that is the local turn pipeline.
* ``standalone``: this orchestrator is always used.
* ``auto``: this orchestrator is used only when an LLM provider is configured.

``elevenlabs`` is still accepted as an alias for ``pipeline`` so an existing
``.env`` keeps working; it is not the canonical value name any more.

Failures are always typed ``AgentReply(ok=False, reason=...)``; ``meta_runtime``
hands the conversation to the Human Inbox.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import hashlib
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.providers.base import AgentReply, AudioClip, ProviderError, ProviderNotConfigured
from src.providers.llm import LLMMessage, LLMRequest, LLMToolSpec
from src.providers.registry import ProviderRegistry, get_registry
from src.providers.stt import STTRequest
from src.providers.tts import TTSRequest, VoiceSpec

log = logging.getLogger(__name__)

OrchestratorMode = Literal["pipeline", "standalone", "auto"]

# Values accepted by ``AGENT_ORCHESTRATOR``; ``elevenlabs`` is a rename alias.
_MODE_ALIASES: Final = {"elevenlabs": "pipeline"}

MAX_TOOL_ROUNDS = 3
# Total budget for one turn (the webhook is processed synchronously). A voice
# note also downloads, transcribes, synthesizes and uploads.
TEXT_BUDGET_S = 20.0
VOICE_BUDGET_S = 40.0
LLM_TURNS = 20  # history sent to the model
FLOW_TURNS = 120  # the Flow needs more history: one need can collect many fields
MAX_REPLY_CHARS = 4096
MAX_TOOL_RESULT_CHARS = 6000
TOOL_NAMES: tuple[str, ...] = ("search_business_info", "create_ticket", "escalate")
_CAPTURE_KEYS = ("kebutuhan", "nama", "tanggal", "jam", "pax", "catatan")
_DELIVERED = frozenset({"sent", "delivered", "read"})
_URL = re.compile(r"https?://", re.IGNORECASE)
_TENANT_UUID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

CHAT_RULES = (
    "## CHAT_CHANNEL\n"
    "- You answer WhatsApp messages, not phone calls: 'caller' means a chat customer.\n"
    "- Reply in 1-3 short sentences, plain text without voice markup, in the customer's language.\n"
    "- Only greet when the chat history is still empty.\n"
    "- Business facts come only from this prompt or from search_business_info; if absent, "
    "say so honestly and offer a staff follow-up. Never promise availability.\n"
)

CHAT_RULES_ID = (
    "## KANAL_CHAT\n"
    "- Kamu membalas pesan WhatsApp, bukan panggilan telepon: 'penelepon' berarti pelanggan chat.\n"
    "- Jawab singkat (1-3 kalimat), teks biasa tanpa markup suara, dalam bahasa pelanggan.\n"
    "- Sapaan pembuka hanya bila riwayat chat masih kosong.\n"
    "- Fakta bisnis hanya dari prompt ini atau hasil search_business_info; bila tidak ada, "
    "katakan jujur dan tawarkan bantuan staf. Jangan menjanjikan ketersediaan.\n"
)

ProfileLoader = Callable[[str], "TenantProfile"]
HistoryReader = Callable[[str, str], "tuple[Sequence[Mapping[str, Any]], int]"]
MediaFetcher = Callable[[str, MediaRef], Awaitable[AudioClip]]
ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[Mapping[str, Any]]]
BookingHook = Callable[[str, str, ChannelInboundEvent], "AgentReply | None"]


# ---------------------------------------------------------------------------
# Mode
# ---------------------------------------------------------------------------


def orchestrator_mode() -> OrchestratorMode:
    value = os.environ.get("AGENT_ORCHESTRATOR", "pipeline").strip().lower()
    value = _MODE_ALIASES.get(value, value)
    return value if value in ("standalone", "auto") else "pipeline"  # type: ignore[return-value]


def standalone_active(registry: ProviderRegistry | None = None) -> bool:
    """True when chat replies use this orchestrator (see the module docstring)."""
    mode = orchestrator_mode()
    if mode == "auto":
        return (registry or get_registry()).available("llm")
    return mode == "standalone"


def orchestrator_handles_audio(registry: ProviderRegistry | None = None) -> bool:
    """Inbound voice notes may be processed by AI: standalone mode is active and STT is available."""
    reg = registry or get_registry()
    return standalone_active(reg) and reg.available("stt")


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VoiceAgentReply(AgentReply):
    """``AgentReply`` plus an optional voice note and a handoff after the reply is sent.

    The inherited ``to_payload()`` intentionally never carries audio bytes.
    """

    audio: AudioClip | None = None
    handoff_reason: str | None = None


def as_voice_reply(reply: AgentReply, **extra: Any) -> VoiceAgentReply:
    base = {f.name: getattr(reply, f.name) for f in dataclasses.fields(AgentReply)}
    if isinstance(reply, VoiceAgentReply):
        base.update(audio=reply.audio, handoff_reason=reply.handoff_reason)
    base.update(extra)
    return VoiceAgentReply(**base)


@dataclass(frozen=True)
class TenantProfile:
    tenant_id: str
    name: str = ""
    vertical: str = ""
    agent_config: Mapping[str, Any] = field(default_factory=dict)
    voice_id: str = ""

    @property
    def language(self) -> str:
        # English-first default; an Indonesian deployment sets agent_config.language.
        return str(self.agent_config.get("language") or "en")

    @property
    def indonesian(self) -> bool:
        return self.language.strip().lower().startswith("id")


# ---------------------------------------------------------------------------
# Default data sources (DB/Graph) — every one of them is injectable in tests
# ---------------------------------------------------------------------------


def load_profile(tenant_id: str) -> TenantProfile:
    """Tenant profile from the DB. An unreadable snapshot raises (caller: handoff)."""
    from src.control_plane import db

    tid = str(tenant_id or "").strip()
    if not _TENANT_UUID.match(tid):
        raise LookupError("tenant not found")
    text = db.psql(
        "SELECT coalesce(to_jsonb(t)::text,'null') FROM ("
        "SELECT name, vertical, agent_config FROM public.tenants "
        f"WHERE id='{tid}' LIMIT 1) t",
        tuples_only=True,
    ).strip()
    if not text or text == "null":
        raise LookupError("tenant not found")
    row = json.loads(text)
    if not isinstance(row, dict):
        raise LookupError("tenant snapshot is not an object")
    config = row.get("agent_config")
    config = config if isinstance(config, dict) else {}
    return TenantProfile(
        tenant_id=tid,
        name=str(row.get("name") or "").strip(),
        vertical=str(row.get("vertical") or "").strip(),
        agent_config=config,
        voice_id=str(config.get("voice_id") or "").strip(),
    )


def read_history(tenant_id: str, conversation: str) -> tuple[list[Mapping[str, Any]], int]:
    """Human Inbox messages (old → new) plus the thread generation. Unreadable = empty history."""
    from src import inbox_wa

    try:
        rows = inbox_wa.list_messages(tenant_id, conversation, limit=FLOW_TURNS).get("items") or []
    except Exception as exc:
        log.warning("chat history unavailable (%s)", type(exc).__name__)
        rows = []
    try:
        generation = int((inbox_wa.thread(tenant_id, conversation) or {}).get("generation") or 0)
    except Exception:
        generation = 0
    return list(rows), generation


async def fetch_media(tenant_id: str, media: MediaRef) -> AudioClip:
    """Download an inbound voice note through the WhatsApp adapter (this tenant's binding only)."""
    from src.channels.whatsapp_meta import ADAPTER
    from src.meta_channel import binding_for_tenant

    if not media.provider_id:
        raise LookupError("media has no provider id")
    binding = await asyncio.to_thread(binding_for_tenant, tenant_id)
    if not binding:
        raise LookupError("WhatsApp binding is not available")
    data, mime = await ADAPTER.download_media(binding, media.provider_id)
    return AudioClip(data=data, mime=media.mime_type or mime)


async def execute_tool(name: str, args: dict[str, Any]) -> Mapping[str, Any]:
    from src.tools import TOOL_DISPATCH

    return await TOOL_DISPATCH[name](args)


def booking_lookup(tenant_id: str, conversation: str, event: ChannelInboundEvent) -> AgentReply | None:
    """An existing reservation/booking offer (only when the tenant enables it)."""
    from src.booking_inbox import booking_reply

    return booking_reply(tenant_id, conversation, event)


# ---------------------------------------------------------------------------
# Turn pieces
# ---------------------------------------------------------------------------


def chat_call_id(tenant_id: str, conversation: str, generation: int) -> str:
    """Ticket key per chat ownership epoch; the customer number is never stored raw."""
    digest = hashlib.sha256(f"{tenant_id}:{conversation}:{generation}".encode()).hexdigest()
    return "wa-chat:" + digest[:32]


def history_turns(
    rows: Sequence[Mapping[str, Any]], current: str, *, exclude_event_id: str, epoch_only: bool = False
) -> list[dict[str, str]]:
    """Role/content turns; the current message appears exactly once as the last turn.

    ``epoch_only``: start after the latest staff mode-change marker (a ``system``
    row written by ``inbox_wa.set_mode``) so a request already handed to staff is
    not replayed by the Flow.
    """
    turns: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, Mapping) or row.get("provider_message_id") == exclude_event_id:
            continue
        if epoch_only and row.get("direction") == "outbound" and row.get("sender") == "system":
            turns.clear()
            continue
        body = str(row.get("body") or "").strip()
        if not body:
            continue
        if row.get("direction") == "inbound":
            turns.append({"role": "user", "content": body})
        elif row.get("direction") == "outbound" and row.get("status") in _DELIVERED:
            turns.append({"role": "assistant", "content": body})
    turns.append({"role": "user", "content": current})
    return turns


def tool_specs() -> list[LLMToolSpec]:
    """Tenant tool schemas from ``src.tools`` without the ``vertical`` argument (pinned server-side)."""
    from src.tools import TOOLS_SCHEMA

    specs: list[LLMToolSpec] = []
    for entry in TOOLS_SCHEMA:
        fn = entry.get("function") or {}
        if fn.get("name") not in TOOL_NAMES:
            continue
        params = copy.deepcopy(fn.get("parameters") or {})
        props = params.setdefault("properties", {})
        props.pop("vertical", None)
        params["required"] = [k for k in params.get("required") or [] if k in props]
        specs.append(
            LLMToolSpec(name=fn["name"], description=fn.get("description", ""), parameters=params)
        )
    return specs


def _tool_params(name: str) -> dict[str, Any]:
    return next((s.parameters for s in tool_specs() if s.name == name), {})


async def run_tool(
    name: str,
    raw_args: Mapping[str, Any] | None,
    *,
    tenant_id: str,
    call_id: str,
    vertical: str,
    executor: ToolExecutor,
    request_text: str = "",
) -> dict[str, Any]:
    """Run one tenant tool. Tenant/conversation/vertical always come from the server context.

    ``request_text`` fills an empty ``kebutuhan`` so a request is recorded verbatim.
    """
    from src import tools
    from src.booking import vertical_var
    from src.call_context import call_id_var, tenant_id_var

    if name not in TOOL_NAMES:
        return {"ok": False, "error": f"unknown tool: {name}"}
    params = _tool_params(name)
    args: dict[str, Any] = {k: v for k, v in (raw_args or {}).items() if k in params.get("properties", {})}
    if name == "create_ticket" and not args.get("kebutuhan") and request_text:
        args["kebutuhan"] = request_text[:300]
    missing = [k for k in params.get("required", []) if args.get(k) in (None, "")]
    if missing:
        return {"ok": False, "error": f"missing required slots: {', '.join(missing)}"}
    # Allowlist + server-owned keys: model arguments cannot choose another tenant or ticket.
    args.update(__tenant_id__=tenant_id, _tenant_id=tenant_id, __call_id__=call_id, _call_id=call_id)
    tokens = (tenant_id_var.set(tenant_id), call_id_var.set(call_id), vertical_var.set(vertical or None))
    try:
        check = tools.validate_tool_call(name, args)
        if not check.get("ok"):
            return dict(check)
        result = await executor(name, args)
    except Exception as exc:
        log.warning("chat tool %s failed (%s)", name, type(exc).__name__)
        return {"ok": False, "error": "tool_failed"}
    finally:
        vertical_var.reset(tokens[2])
        call_id_var.reset(tokens[1])
        tenant_id_var.reset(tokens[0])
    return dict(result) if isinstance(result, Mapping) else {"ok": False, "error": "tool_invalid_result"}


def system_prompt(profile: TenantProfile) -> str:
    try:
        from src.prompts.tenant_prompt import build_tenant_system_prompt

        base = build_tenant_system_prompt(
            dict(profile.agent_config), profile.name, None, profile.vertical or None
        )
    except Exception as exc:
        log.warning("tenant prompt unavailable (%s)", type(exc).__name__)
        base = f"## PERSONA\nYou are the WhatsApp assistant for {profile.name or 'this business'}."
    rules = CHAT_RULES_ID if profile.indonesian else CHAT_RULES
    return base + "\n\n" + rules


def _flow_step(profile: TenantProfile, turns: list[dict[str, str]]) -> Any:
    """Published Flow step; ``None`` when the tenant has no Flow or it cannot be read."""
    from src.prompts.tenant_prompt import tenant_has_flow

    config = dict(profile.agent_config)
    if not tenant_has_flow(config):
        return None
    try:
        from src.flow.chat import decide
        from src.flow.schema import flow_from_tenant

        flow, _migrated = flow_from_tenant(config, None, vertical=profile.vertical)
        offerings = config.get("offerings") if isinstance(config.get("offerings"), list) else None
        return decide(flow, turns, offerings, locale=profile.language)
    except Exception as exc:
        log.warning("chat flow unavailable (%s)", type(exc).__name__)
        return None


async def _apply_flow(
    step: Any, profile: TenantProfile, tool: Callable[..., Awaitable[dict]]
) -> VoiceAgentReply | None:
    """ask/link are answered deterministically; capture/handoff record then hand over to staff."""
    if step is None or not step.need:
        return None
    name = str(step.need.get("name") or "request")
    indonesian = profile.indonesian
    if step.action == "ask" and step.question:
        return VoiceAgentReply(True, text=step.question)
    if step.action == "link":
        url = str(step.need.get("link") or "").strip()
        text = (
            f"Ini tautan untuk {name}: {url}"
            if indonesian
            else f"Here's the link for {name}: {url}"
        )
        return VoiceAgentReply(True, text=text)
    if step.action == "capture":
        slots = step.ticket_slots()
        result = await tool(
            "create_ticket",
            {k: slots[k] for k in _CAPTURE_KEYS if slots.get(k) not in (None, "")},
        )
        if not result.get("ok"):
            return VoiceAgentReply(False, reason="ticket_failed", detail=str(result.get("error") or "")[:200])
        text = (
            f"Terima kasih, permintaan {name} sudah saya catat dan teruskan ke tim. Mereka akan membalas di sini."
            if indonesian
            else f"Thanks, I've recorded your request ({name}) and passed it to our team. They'll reply here."
        )
        return VoiceAgentReply(True, text=text, handoff_reason="needs_staff_decision")
    if step.action == "handoff":
        text = (
            f"Saya teruskan soal {name} ke tim. Mereka akan membalas di sini."
            if indonesian
            else f"I've passed your request ({name}) to our team. They'll reply here."
        )
        return VoiceAgentReply(True, text=text, handoff_reason="workflow_handoff")
    return None  # answer/unmatched → LLM


async def _complete(
    llm: Any, prompt: str, turns: list[dict[str, str]], tool: Callable[..., Awaitable[dict]]
) -> tuple[str, list[str]]:
    """Bounded tool-calling loop. The last round forces a text answer."""
    messages = [LLMMessage(role="system", content=prompt)] + [
        LLMMessage(role=turn["role"], content=turn["content"]) for turn in turns[-LLM_TURNS:]  # type: ignore[arg-type]
    ]
    specs = tool_specs()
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


async def _transcribe(
    registry: ProviderRegistry, tenant_id: str, media: MediaRef, profile: TenantProfile, fetch: MediaFetcher
) -> str | AgentReply:
    try:
        stt = registry.resolve("stt")
    except ProviderNotConfigured:
        return AgentReply(False, reason="unsupported_media", detail="STT is not configured")
    try:
        clip = await fetch(tenant_id, media)
    except Exception as exc:
        log.warning("voice note download failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="media_unavailable", detail=str(getattr(exc, "code", "") or type(exc).__name__))
    try:
        transcript = await stt.transcribe(STTRequest(audio=clip, prompt=profile.name))
    except Exception as exc:
        log.warning("voice note transcription failed (%s)", type(exc).__name__)
        return AgentReply(False, reason="stt_failed", detail=type(exc).__name__)
    text = str(getattr(transcript, "text", "") or "").strip()
    return text[:MAX_REPLY_CHARS] if text else AgentReply(False, reason="stt_empty", detail="empty transcript")


async def _speak(registry: ProviderRegistry, text: str, profile: TenantProfile) -> AudioClip | None:
    """TTS is fail-soft. Replies containing a link stay text-only so the link can be tapped."""
    if _URL.search(text):
        return None
    try:
        tts = registry.resolve_or_none("tts")
        if tts is None:
            return None
        result = await tts.synthesize(
            TTSRequest(text=text, voice=VoiceSpec(id=profile.voice_id, language=profile.language), format="opus")
        )
    except Exception as exc:
        log.warning("voice reply synthesis failed (%s)", type(exc).__name__)
        return None
    audio = getattr(result, "audio", None)
    return audio if isinstance(audio, AudioClip) and audio.data else None


async def _finish(registry: ProviderRegistry, reply: AgentReply, profile: TenantProfile, voice_in: bool) -> AgentReply:
    if not reply.ok or not voice_in or not reply.text:
        return reply
    return as_voice_reply(reply, audio=await _speak(registry, reply.text, profile))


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


async def _model_answer(
    registry: ProviderRegistry, profile: TenantProfile, turns: list[dict[str, str]], tool: Callable[..., Awaitable[dict]]
) -> tuple[str, list[str]] | AgentReply:
    """Model answer plus the write tools it used; provider failures stay typed."""
    try:
        llm = registry.resolve("llm")
    except ProviderNotConfigured as exc:
        return AgentReply(False, reason="provider_not_configured", detail=str(exc)[:200])
    try:
        answer, wrote = await _complete(llm, system_prompt(profile), turns, tool)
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
    flow_reply = await _apply_flow(_flow_step(profile, epoch), profile, tool)
    if flow_reply is not None:
        return await _finish(registry, flow_reply, profile, voice_in)
    answered = await _model_answer(registry, profile, turns, tool)
    if isinstance(answered, AgentReply):
        return answered
    return await _finish(registry, _model_answer_reply(*answered), profile, voice_in)


__all__ = [
    "CHAT_RULES",
    "MAX_TOOL_ROUNDS",
    "TEXT_BUDGET_S",
    "TOOL_NAMES",
    "VOICE_BUDGET_S",
    "TenantProfile",
    "VoiceAgentReply",
    "as_voice_reply",
    "chat_call_id",
    "fetch_media",
    "history_turns",
    "load_profile",
    "orchestrator_handles_audio",
    "orchestrator_mode",
    "read_history",
    "reply",
    "run_tool",
    "standalone_active",
    "system_prompt",
    "tool_specs",
]
