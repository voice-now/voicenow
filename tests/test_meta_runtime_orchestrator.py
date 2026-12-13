"""Runtime + seam with the standalone orchestrator: inbound/outbound voice, fallback, handoff."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from src.channels.base import ChannelSendResult
from src.channels.gate import GateDecision
from src.contracts.d24 import ChannelInboundEvent, MediaRef, UsageState
from src.meta_voice import reply_to_message as real_reply_to_message
from src.orchestrator import whatsapp as orch
from src.providers.base import AgentReply, AudioClip
from src.providers.registry import register, reset_registry
from src.providers.stub import StubLLMProvider, StubSTTProvider, StubTTSProvider

TENANT = "11111111-1111-1111-1111-111111111111"
VOICE = (MediaRef(kind="audio", mime_type="audio/ogg; codecs=opus", provider_id="media-1"),)
OGG = AudioClip(data=b"OggS-reply", mime="audio/ogg; codecs=opus")


def _event(
    text: str | None = "halo", *, media: tuple[MediaRef, ...] = (), event_id: str = "wamid.A"
) -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=event_id,
        kind="message",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        text=text,
        media=media,
    )


class TextAdapter:
    def __init__(self) -> None:
        self.texts: list[dict] = []
        self.text_result = ChannelSendResult.sent("wamid.TEXT")

    async def send_text(self, binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        self.texts.append({"to": to, "text": text, "key": idempotency_key})
        return self.text_result


class AudioAdapter(TextAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.audios: list[dict] = []
        self.audio_result = ChannelSendResult.sent("wamid.AUDIO")

    async def send_audio(
        self,
        binding,
        to,
        audio,
        *,
        mime_type="audio/ogg",
        voice_note=True,
        last_inbound_at=None,
        idempotency_key=None,
    ):
        self.audios.append(
            {
                "to": to,
                "audio": audio,
                "mime_type": mime_type,
                "voice_note": voice_note,
                "key": idempotency_key,
            }
        )
        return self.audio_result


def _usage() -> UsageState:
    return UsageState(
        tenant_id=TENANT,
        balance=1500,
        limit_units=1500,
        used_units=0,
        concurrency_active=0,
        concurrency_cap=2,
    )


@pytest.fixture()
def runtime(monkeypatch):
    """Pipeline without DB/network; the agent reply is controlled through ``state['reply']``."""
    from src import inbox_wa, meta_runtime, meta_voice
    from src.control_plane import usage_limits as ledger
    from src.channels import gate

    state = {
        "handoffs": [],
        "records": [],
        "charges": [],
        "replies": 0,
        "reply": AgentReply(True, text="Halo!"),
    }
    adapter = AudioAdapter()
    state["adapter"] = adapter

    def record_inbound(tenant, *, event_id, sender, text, occurred_at=None, media=(), channel="whatsapp"):
        return inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        )

    def record_ai_reply(
        tenant,
        *,
        conversation,
        text,
        inbound_event_id,
        provider_message_id,
        status="sent",
        provider_error=None,
        channel="whatsapp",
        booking_offer=None,
    ):
        state["records"].append(
            {
                "conversation": conversation,
                "text": text,
                "event": inbound_event_id,
                "status": status,
                "provider_message_id": provider_message_id,
                "booking_offer": booking_offer,
            }
        )
        return {"id": "m1"}

    async def reply_to_message(tenant, event):
        state["replies"] += 1
        return state["reply"]

    monkeypatch.setattr(inbox_wa, "record_inbound", record_inbound)
    monkeypatch.setattr(inbox_wa, "record_ai_reply", record_ai_reply)
    monkeypatch.setattr(inbox_wa, "has_ai_reply", lambda tenant, event_id, **kw: False)
    monkeypatch.setattr(
        inbox_wa,
        "ai_allowed",
        lambda tenant, conversation, **kw: {"allowed": True, "reason": "ok", "window_open": True},
    )
    monkeypatch.setattr(
        inbox_wa, "last_inbound_at", lambda tenant, conversation, **kw: datetime.now(timezone.utc)
    )
    monkeypatch.setattr(
        inbox_wa, "handoff", lambda tenant, conversation, reason, **kw: state["handoffs"].append(reason)
    )
    monkeypatch.setattr(meta_voice, "reply_to_message", reply_to_message)
    monkeypatch.setattr(ledger, "record_chat_reply", lambda tenant, ref, **kw: state["charges"].append(ref))
    monkeypatch.setattr(
        gate,
        "preflight",
        lambda tenant, call_id, **kw: GateDecision(True, "ok", _usage(), channel="whatsapp", alerts=()),
    )
    monkeypatch.setattr(
        meta_runtime,
        "_binding",
        lambda tenant, *args: {"tenant_id": TENANT, "phone_number_id": "1234567890", "access_token": "tok"},
    )
    monkeypatch.setattr(meta_runtime, "get_adapter", lambda kind: state["adapter"])
    monkeypatch.setattr(meta_runtime, "_chat_access_denial", lambda tenant, channel="whatsapp": None)
    monkeypatch.setattr(meta_runtime, "orchestrator_handles_audio", lambda: True)
    from src import booking_inbox

    monkeypatch.setattr(booking_inbox, "booking_reply", lambda tenant, chat, event: None)
    return state


def _process(event):
    from src import meta_runtime

    return asyncio.run(meta_runtime.process_event(TENANT, event))


# ---------------------------------------------------------------------------
# Inbound media gate
# ---------------------------------------------------------------------------


def test_voice_note_reaches_agent_when_orchestrator_handles_audio(runtime, monkeypatch):
    from src import meta_runtime

    monkeypatch.setattr(meta_runtime, "_stt_available", lambda: False)
    outcome = _process(_event(None, media=VOICE))
    assert outcome.action == "ai_replied" and runtime["replies"] == 1


def test_voice_note_stays_human_when_audio_is_not_supported(runtime, monkeypatch):
    from src import meta_runtime

    monkeypatch.setattr(meta_runtime, "_stt_available", lambda: False)
    monkeypatch.setattr(meta_runtime, "orchestrator_handles_audio", lambda: False)
    outcome = _process(_event(None, media=VOICE))
    assert outcome.reason == "unsupported_media" and runtime["handoffs"] == ["unsupported_media"]
    assert runtime["replies"] == 0 and runtime["charges"] == []


def test_image_without_caption_is_still_unsupported(runtime):
    outcome = _process(_event(None, media=(MediaRef(kind="image", provider_id="img-1"),)))
    assert outcome.reason == "unsupported_media" and runtime["replies"] == 0


# ---------------------------------------------------------------------------
# Send audio / text fallback
# ---------------------------------------------------------------------------


def test_reply_with_audio_is_sent_as_voice_note(runtime):
    runtime["reply"] = orch.VoiceAgentReply(True, text="Kami buka sampai jam 10.", audio=OGG)

    outcome = _process(_event(None, media=VOICE))

    adapter = runtime["adapter"]
    assert outcome.action == "ai_replied" and outcome.provider_message_id == "wamid.AUDIO"
    assert adapter.audios == [
        {"to": "628111222333", "audio": OGG.data, "mime_type": OGG.mime,
         "voice_note": True, "key": "wamid.A"}
    ]
    assert adapter.texts == []
    record = runtime["records"][0]
    assert record["text"] == "Kami buka sampai jam 10." and record["provider_message_id"] == "wamid.AUDIO"
    assert runtime["charges"] == ["wamid.A"]


def test_failed_voice_note_falls_back_to_text(runtime):
    runtime["reply"] = orch.VoiceAgentReply(True, text="Siap.", audio=OGG)
    runtime["adapter"].audio_result = ChannelSendResult.failed("format", error_code="unsupported_audio_mime")

    outcome = _process(_event(None, media=VOICE))

    adapter = runtime["adapter"]
    assert outcome.action == "ai_replied" and outcome.provider_message_id == "wamid.TEXT"
    assert len(adapter.audios) == 1 and adapter.texts[0]["text"] == "Siap."
    assert runtime["records"][0]["provider_message_id"] == "wamid.TEXT"


def test_adapter_without_audio_support_sends_text(runtime):
    runtime["adapter"] = TextAdapter()
    runtime["reply"] = orch.VoiceAgentReply(True, text="Siap.", audio=OGG)
    outcome = _process(_event(None, media=VOICE))
    assert outcome.action == "ai_replied" and runtime["adapter"].texts[0]["text"] == "Siap."


def test_plain_reply_never_calls_send_audio(runtime):
    outcome = _process(_event("halo"))
    assert outcome.action == "ai_replied"
    assert runtime["adapter"].audios == [] and runtime["adapter"].texts[0]["text"] == "Halo!"


# ---------------------------------------------------------------------------
# Handoff after the reply
# ---------------------------------------------------------------------------


def test_handoff_reason_moves_chat_to_staff_after_successful_send(runtime):
    runtime["reply"] = orch.VoiceAgentReply(True, text="Sudah saya teruskan.", handoff_reason="needs_staff_decision")
    outcome = _process(_event("tolong reservasi"))
    assert outcome.action == "ai_replied" and runtime["handoffs"] == ["needs_staff_decision"]


def test_failed_send_reports_send_failure_not_flow_handoff(runtime):
    runtime["reply"] = orch.VoiceAgentReply(True, text="Sudah saya teruskan.", handoff_reason="needs_staff_decision")
    runtime["adapter"].text_result = ChannelSendResult.failed("down", error_code="network")
    outcome = _process(_event("tolong reservasi"))
    assert outcome.action == "human_inbox" and runtime["handoffs"] == ["provider_send_failed"]


# ---------------------------------------------------------------------------
# meta_voice seam
# ---------------------------------------------------------------------------


@pytest.fixture()
def seams(monkeypatch):
    from src import meta_voice

    meta_voice.reset_seams()
    reset_registry()
    monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)
    yield meta_voice
    meta_voice.reset_seams()
    reset_registry()


def test_standalone_mode_resolves_orchestrator_replier(seams, monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")
    replier = seams._resolve_replier()
    assert replier is not None and replier.__qualname__.startswith("standalone_replier")


def test_registered_replier_wins_over_mode(seams, monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")

    async def custom(tenant, event):
        return AgentReply(True, text="custom")

    seams.register_replier(custom)
    assert seams._resolve_replier() is custom


class _RecordingLLM(StubLLMProvider):
    """Stub LLM that keeps every request so the turn prompt/tools can be asserted."""

    def __init__(self, echo: str) -> None:
        super().__init__(echo=echo)
        self.requests: list = []

    async def complete(self, req):  # noqa: ANN001 - mirrors the provider seam
        self.requests.append(req)
        return await super().complete(req)


def test_default_auto_mode_resolves_the_orchestrator_when_an_llm_is_configured(seams, monkeypatch):
    # Decision 3A: an unset mode means `auto`; a configured LLM selects the
    # unified orchestrator, and no LLM means the local pipeline stays in charge.
    monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)
    assert seams._resolve_replier() is None
    register("llm", StubLLMProvider(echo="Halo dari orchestrator"))
    replier = seams._resolve_replier()
    assert replier is not None and replier.__qualname__.startswith("standalone_replier")


def test_explicit_pipeline_mode_keeps_the_local_turn_pipeline(seams, monkeypatch):
    # The old default stays available when written down explicitly: explicit
    # `pipeline` (and its `elevenlabs` alias) maps to the local turn pipeline.
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "pipeline")
    assert seams._resolve_replier() is None
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "elevenlabs")
    assert seams._resolve_replier() is None

    register("llm", StubLLMProvider())
    replier = seams._resolve_replier()
    assert replier is not None and replier.__module__ == "src.meta_voice"
    assert "standalone" not in replier.__qualname__


def test_explicit_pipeline_mode_routes_directly_to_run_turn(seams, monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "pipeline")
    monkeypatch.setattr(orch, "reply", lambda *a, **k: pytest.fail("orchestrator must not run"))
    register("llm", StubLLMProvider(echo="Halo pipeline"))
    result = asyncio.run(seams.reply_to_message(TENANT, _event("halo")))
    assert result.ok and result.text == "Halo pipeline"


def test_auto_mode_without_llm_keeps_the_local_pipeline(seams, monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "auto")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("QWEN_BASE_URL", raising=False)
    assert seams._resolve_replier() is None


def test_default_auto_mode_uses_the_unified_orchestrator_with_a_tenant_profile(seams, monkeypatch):
    """Default reply_to_message runs the orchestrator turn: Flow, prompt and tools."""
    from src.flow.schema import default_flow_for_vertical

    monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)
    calls: list[str] = []
    original = orch.reply

    async def spy(tenant_id, event, **kwargs):
        calls.append(tenant_id)
        return await original(tenant_id, event, **kwargs)

    monkeypatch.setattr(orch, "reply", spy)
    llm = _RecordingLLM("Halo dari orchestrator")
    register("llm", llm)
    profile = orch.TenantProfile(
        tenant_id=TENANT,
        name="Warung Senja",
        vertical="restaurant",
        agent_config={"flow": default_flow_for_vertical("restaurant")},
        voice_id="v-1",
    )
    monkeypatch.setattr(orch, "load_profile", lambda tenant: profile)
    monkeypatch.setattr(orch, "read_history", lambda tenant, conversation: ([], 0))

    # The published Flow answers deterministically: the neutral pipeline would
    # have called the model instead.
    flow = asyncio.run(seams.reply_to_message(TENANT, _event("mau reservasi meja")))
    assert flow.ok and flow.text == "Untuk berapa orang?"
    assert llm.requests == [] and calls == [TENANT]

    # A non-Flow question goes to the model with the tenant prompt and tools.
    answer = asyncio.run(seams.reply_to_message(TENANT, _event("jam buka?")))
    assert answer.ok and answer.text == "Halo dari orchestrator"
    request = llm.requests[0]
    assert "Warung Senja" in request.messages[0].content
    assert {tool.name for tool in request.tools} == set(orch.TOOL_NAMES)


def test_auto_mode_without_a_profile_falls_back_to_the_neutral_turn(seams, monkeypatch):
    """Decision 3A: an unreadable profile degrades to run_turn in default mode."""
    monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)

    def missing(tenant):
        raise LookupError("tenant not found")

    monkeypatch.setattr(orch, "load_profile", missing)
    register("llm", StubLLMProvider(echo="Halo netral"))
    result = asyncio.run(seams.reply_to_message(TENANT, _event("halo")))
    assert result.ok and result.text == "Halo netral"


def test_strict_standalone_without_a_profile_keeps_the_typed_failure(seams, monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")

    def missing(tenant):
        raise LookupError("tenant not found")

    monkeypatch.setattr(orch, "load_profile", missing)
    register("llm", StubLLMProvider(echo="Halo netral"))
    result = asyncio.run(seams.reply_to_message(TENANT, _event("halo")))
    assert not result.ok and result.reason == "profile_unavailable"


def test_reply_normalization_keeps_audio_offer_and_handoff(seams):
    async def voiced(tenant, event):
        return orch.VoiceAgentReply(
            True, text=" Halo ", booking_offer="offer-1", audio=OGG, handoff_reason="escalated"
        )

    async def booked(tenant, event):
        return AgentReply(True, text="Lanjutkan?", booking_offer="offer-2")

    seams.register_replier(voiced)
    first = asyncio.run(seams.reply_to_message(TENANT, _event()))
    assert first.text == "Halo" and first.audio is OGG
    assert first.booking_offer == "offer-1" and first.handoff_reason == "escalated"

    seams.register_replier(booked)
    second = asyncio.run(seams.reply_to_message(TENANT, _event()))
    assert type(second) is AgentReply and second.booking_offer == "offer-2"


def test_standalone_reply_has_total_time_budget(seams, monkeypatch):
    async def slow(tenant_id, event):
        await asyncio.sleep(1)
        return AgentReply(True, text="terlambat")

    monkeypatch.setattr(orch, "reply", slow)
    monkeypatch.setattr(orch, "TEXT_BUDGET_S", 0.01)
    result = asyncio.run(seams.standalone_replier()(TENANT, _event()))
    assert not result.ok and result.reason == "orchestrator_timeout"


def test_orchestrator_failure_reason_is_preserved_by_seam(seams, monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")
    register("llm", StubLLMProvider())  # STT is not bound
    monkeypatch.setattr(orch, "load_profile", lambda tenant: orch.TenantProfile(tenant_id=tenant))
    result = asyncio.run(seams.reply_to_message(TENANT, _event(None, media=VOICE)))
    assert not result.ok and result.reason == "unsupported_media"


# ---------------------------------------------------------------------------
# End-to-end: webhook event → runtime → seam → orchestrator → outbound voice note
# ---------------------------------------------------------------------------


def test_voice_note_end_to_end_with_standalone_orchestrator(runtime, seams, monkeypatch):
    from src import meta_runtime

    monkeypatch.setattr(seams, "reply_to_message", real_reply_to_message)  # real seam, not the fixture
    monkeypatch.setattr(meta_runtime, "orchestrator_handles_audio", orch.orchestrator_handles_audio)
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")
    register("llm", StubLLMProvider(echo="Kami buka sampai jam 10 malam."))
    register("stt", StubSTTProvider("buka sampai jam berapa?"))
    register("tts", StubTTSProvider())
    monkeypatch.setattr(orch, "load_profile", lambda tenant: orch.TenantProfile(tenant_id=tenant, name="Warung Senja"))
    monkeypatch.setattr(orch, "read_history", lambda tenant, conversation: ([], 1))

    async def fetch(tenant_id, media):
        return AudioClip(data=b"OggS-in", mime=media.mime_type or "audio/ogg")

    monkeypatch.setattr(orch, "fetch_media", fetch)

    outcome = _process(_event(None, media=VOICE))

    adapter = runtime["adapter"]
    assert outcome.action == "ai_replied" and outcome.units_charged == 1
    # The stub TTS returns WAV; the fake adapter accepts it (the real adapter
    # rejects it and falls back to text).
    assert adapter.audios and adapter.audios[0]["mime_type"] == "audio/wav" and adapter.audios[0]["audio"]
    assert runtime["records"][0]["text"] == "Kami buka sampai jam 10 malam."
    assert runtime["handoffs"] == []
