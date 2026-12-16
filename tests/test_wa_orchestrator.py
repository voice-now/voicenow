"""Standalone WhatsApp chat & voice-note orchestrator — no network and no DB."""

from __future__ import annotations

import asyncio
from datetime import datetime, UTC

import pytest

from src.contracts.d24 import ChannelInboundEvent, MediaRef
from src.flow.schema import default_flow_for_vertical
from src.orchestrator import whatsapp as orch
from src.providers.base import AgentReply, AudioClip, ProviderTimeout
from src.providers.llm import LLMRequest, LLMResponse, LLMToolCall
from src.providers.registry import ProviderRegistry
from src.providers.stub import StubLLMProvider, StubSTTProvider, StubTTSProvider
from src.providers.tts import TTSRequest

TENANT = "11111111-1111-1111-1111-111111111111"
PEER = "628111222333"
OGG = AudioClip(data=b"OggS-voice", mime="audio/ogg; codecs=opus")


class ScriptedLLM(StubLLMProvider):
    """Balasan berurutan; mencatat setiap request."""

    name = "scripted-llm"

    def __init__(self, *responses: LLMResponse) -> None:
        super().__init__()
        self.responses = list(responses)
        self.requests: list[LLMRequest] = []

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        return self.responses.pop(0)


class FailingLLM(StubLLMProvider):
    async def complete(self, req: LLMRequest) -> LLMResponse:
        raise ProviderTimeout("timeout")


class FailingTTS(StubTTSProvider):
    async def synthesize(self, req: TTSRequest):
        raise RuntimeError("tts down")


def _text(text: str) -> LLMResponse:
    return LLMResponse(text=text)


def _calls(*calls: tuple[str, dict]) -> LLMResponse:
    return LLMResponse(
        tool_calls=[LLMToolCall(id=f"c{i}", name=name, arguments=args) for i, (name, args) in enumerate(calls)],
        finish_reason="tool_calls",
    )


def _event(text: str | None = "halo", *, media: tuple[MediaRef, ...] = (), event_id: str = "wamid.IN") -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=event_id,
        kind="message",
        sender=PEER,
        recipient="1234567890",
        occurred_at=datetime.now(UTC),
        text=text,
        media=media,
    )


VOICE = (MediaRef(kind="audio", mime_type="audio/ogg; codecs=opus", provider_id="media-1"),)


def _registry(llm=None, stt=None, tts=None) -> ProviderRegistry:
    registry = ProviderRegistry(environ={})
    for kind, provider in (("llm", llm), ("stt", stt), ("tts", tts)):
        if provider is not None:
            registry.bind(kind, provider)
    return registry


def _profile(config: dict | None = None, *, vertical: str = "restaurant") -> orch.TenantProfile:
    return orch.TenantProfile(
        tenant_id=TENANT, name="Warung Senja", vertical=vertical, agent_config=config or {}, voice_id="v-1"
    )


class Harness:
    """Dependensi palsu untuk satu giliran + catatan panggilan tool."""

    def __init__(self, *, rows=(), generation: int = 3, config: dict | None = None, tool_result=None) -> None:
        self.rows = list(rows)
        self.generation = generation
        self.config = config
        self.tool_result = tool_result or {"ok": True, "results": []}
        self.tool_calls: list[tuple[str, dict, str]] = []
        self.booking_calls: list[ChannelInboundEvent] = []
        self.booking_result: AgentReply | None = None
        self.fetched: list[MediaRef] = []

    async def executor(self, name, args):
        from src.call_context import tenant_id_var

        self.tool_calls.append((name, dict(args), tenant_id_var.get()))
        return self.tool_result

    async def fetch(self, tenant_id, media):
        assert tenant_id == TENANT
        self.fetched.append(media)
        return OGG

    def booking(self, tenant_id, conversation, event):
        self.booking_calls.append(event)
        return self.booking_result

    def run(self, event, registry, **overrides):
        kwargs = {
            "registry": registry,
            "profile_loader": lambda tenant: _profile(self.config),
            "history_reader": lambda tenant, conversation: (self.rows, self.generation),
            "media_fetcher": self.fetch,
            "tool_executor": self.executor,
            "booking": self.booking,
        }
        kwargs.update(overrides)
        return asyncio.run(orch.reply(TENANT, event, **kwargs))


# ---------------------------------------------------------------------------
# Mode
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "auto"),
        ("", "pipeline"),
        ("bogus", "pipeline"),
        ("pipeline", "pipeline"),
        ("elevenlabs", "pipeline"),
        ("STANDALONE", "standalone"),
        (" auto ", "auto"),
    ],
)
def test_orchestrator_mode_reads_env_and_defaults_to_auto(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)
    else:
        monkeypatch.setenv("AGENT_ORCHESTRATOR", value)
    assert orch.orchestrator_mode() == expected


def test_default_mode_is_auto_and_uses_the_orchestrator_with_an_llm(monkeypatch):
    """Decision 3A: unset AGENT_ORCHESTRATOR selects the unified turn engine."""
    monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)
    assert orch.orchestrator_mode() == "auto"
    assert orch.standalone_active(_registry()) is False
    assert orch.standalone_active(_registry(llm=StubLLMProvider())) is True


def test_explicit_pipeline_mode_keeps_the_local_turn_pipeline(monkeypatch):
    """The old default stays available when it is written down explicitly."""
    for value in ("pipeline", "elevenlabs"):
        monkeypatch.setenv("AGENT_ORCHESTRATOR", value)
        assert orch.orchestrator_mode() == "pipeline"
        assert orch.standalone_active(_registry(llm=StubLLMProvider())) is False


def test_auto_mode_is_standalone_only_when_llm_is_configured(monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "auto")
    assert orch.standalone_active(_registry()) is False
    assert orch.standalone_active(_registry(llm=StubLLMProvider())) is True
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "pipeline")
    assert orch.standalone_active(_registry(llm=StubLLMProvider())) is False


def test_audio_is_handled_only_with_standalone_mode_and_stt(monkeypatch):
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")
    assert orch.orchestrator_handles_audio(_registry(llm=StubLLMProvider())) is False
    assert orch.orchestrator_handles_audio(_registry(stt=StubSTTProvider())) is True
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "pipeline")
    assert orch.orchestrator_handles_audio(_registry(stt=StubSTTProvider())) is False


def test_voice_reply_is_agent_reply_and_payload_has_no_audio_bytes():
    reply = orch.VoiceAgentReply(True, text="hai", audio=OGG, handoff_reason="escalated")
    assert isinstance(reply, AgentReply)
    assert "audio" not in reply.to_payload() and b"OggS" not in repr(reply.to_payload()).encode()
    upgraded = orch.as_voice_reply(AgentReply(True, text="x", booking_offer="offer-1"), audio=OGG)
    assert upgraded.booking_offer == "offer-1" and upgraded.audio is OGG


# ---------------------------------------------------------------------------
# Teks + riwayat
# ---------------------------------------------------------------------------


def test_text_reply_uses_tenant_prompt_and_history_once():
    rows = [
        {"direction": "inbound", "body": "jam buka?", "provider_message_id": "wamid.OLD", "status": "received"},
        {"direction": "outbound", "body": "Kami buka 10-22.", "status": "delivered"},
        {"direction": "outbound", "body": "gagal terkirim", "status": "failed"},
        {"direction": "inbound", "body": "", "provider_message_id": "wamid.VOICE", "status": "received"},
        {"direction": "inbound", "body": "ada menu vegan?", "provider_message_id": "wamid.IN", "status": "received"},
    ]
    llm = ScriptedLLM(_text("Ada, kami punya tempe bakar."))
    harness = Harness(rows=rows)

    result = harness.run(_event("ada menu vegan?"), _registry(llm=llm))

    assert result.ok and result.text == "Ada, kami punya tempe bakar."
    assert getattr(result, "audio", None) is None and getattr(result, "handoff_reason", None) is None
    request = llm.requests[0]
    assert request.messages[0].role == "system"
    assert "## CHAT_CHANNEL" in request.messages[0].content and "Warung Senja" in request.messages[0].content
    turns = [(m.role, m.content) for m in request.messages[1:]]
    assert turns == [
        ("user", "jam buka?"),
        ("assistant", "Kami buka 10-22."),
        ("user", "ada menu vegan?"),
    ]
    assert {spec.name for spec in request.tools} == set(orch.TOOL_NAMES)
    assert request.tool_choice == "auto"
    assert harness.booking_calls == []  # teks sudah lewat booking_reply di meta_runtime


def test_english_tenant_prompt_locks_english_and_localizes_flow_labels():
    profile = _profile({
        "language": "en",
        "flow": default_flow_for_vertical("restaurant"),
    })
    prompt = orch.system_prompt(profile)
    assert "Reply ONLY in English" in prompt
    assert "Jawab hanya dalam Bahasa Indonesia" not in prompt
    assert "### Table reservation" in prompt
    assert "### Reservasi meja" not in prompt
    assert '"For how many people?"' in prompt


def test_indonesian_tenant_prompt_locks_indonesian_and_keeps_catalogue_labels():
    profile = _profile({
        "language": "id",
        "flow": default_flow_for_vertical("restaurant"),
    })
    prompt = orch.system_prompt(profile)
    assert "Jawab hanya dalam Bahasa Indonesia" in prompt
    assert "Reply ONLY in English" not in prompt
    assert "### Reservasi meja" in prompt
    assert '"Untuk berapa orang?"' in prompt


def test_auto_tenant_prompt_keeps_following_the_customer_language():
    profile = _profile({
        "language": "auto",
        "flow": default_flow_for_vertical("restaurant"),
    })
    prompt = orch.system_prompt(profile)
    assert "in the customer's language" in prompt
    assert "Reply ONLY in English" not in prompt


def test_tool_specs_hide_vertical_and_keep_required_keys():
    specs = {spec.name: spec for spec in orch.tool_specs()}
    assert set(specs) == set(orch.TOOL_NAMES)
    for spec in specs.values():
        assert "vertical" not in spec.parameters["properties"]
        assert set(spec.parameters["required"]) <= set(spec.parameters["properties"])
    assert specs["search_business_info"].parameters["required"] == ["query"]


def test_chat_call_id_is_hashed_and_scoped_to_ownership_epoch():
    first = orch.chat_call_id(TENANT, PEER, 1)
    assert first == orch.chat_call_id(TENANT, PEER, 1)
    assert first != orch.chat_call_id(TENANT, PEER, 2)
    assert first != orch.chat_call_id("22222222-2222-2222-2222-222222222222", PEER, 1)
    assert PEER not in first and first.startswith("wa-chat:")


# ---------------------------------------------------------------------------
# Tool calling
# ---------------------------------------------------------------------------


def test_tool_arguments_cannot_override_server_tenant_or_call():
    llm = ScriptedLLM(
        _calls(("search_business_info", {
            "query": "harga paket",
            "_tenant_id": "other-tenant",
            "__tenant_id__": "evil",
            "tenant_id": "x",
            "_call_id": "foreign-call",
            "vertical": "klinik",
        })),
        _text("Paket mulai 50 ribu."),
    )
    harness = Harness(generation=7)

    result = harness.run(_event("berapa harga paket?"), _registry(llm=llm))

    assert result.ok and result.text == "Paket mulai 50 ribu."
    name, args, context_tenant = harness.tool_calls[0]
    expected_call = orch.chat_call_id(TENANT, PEER, 7)
    assert name == "search_business_info"
    assert args["__tenant_id__"] == args["_tenant_id"] == TENANT
    assert args["__call_id__"] == args["_call_id"] == expected_call
    assert "tenant_id" not in args and "vertical" not in args
    assert args["query"] == "harga paket"
    assert context_tenant == TENANT  # contextvar tool terpasang selama eksekusi
    from src.call_context import tenant_id_var

    assert tenant_id_var.get() == "unknown"  # direset setelah tool
    tool_messages = [m for m in llm.requests[1].messages if m.role == "tool"]
    assert tool_messages and tool_messages[0].tool_call_id == "c0"
    assert getattr(result, "handoff_reason", None) is None  # tool baca tidak menyerahkan chat


def test_unknown_or_invalid_tool_is_not_executed():
    llm = ScriptedLLM(
        _calls(("navigate_browser", {"target": "harga", "reason": "x"}), ("escalate", {"summary": "tanpa alasan"})),
        _text("Baik."),
    )
    harness = Harness()

    result = harness.run(_event("halo"), _registry(llm=llm))

    assert result.ok and harness.tool_calls == []
    contents = [m.content for m in llm.requests[1].messages if m.role == "tool"]
    assert "unknown tool" in contents[0] and "missing required slots" in contents[1]
    assert getattr(result, "handoff_reason", None) is None


def test_ticket_without_need_records_customer_words():
    llm = ScriptedLLM(_calls(("create_ticket", {"nama": "Budi"})), _text("Sudah dicatat."))
    harness = Harness(tool_result={"ok": True, "id": 5})

    harness.run(_event("pesan kue ulang tahun untuk Sabtu"), _registry(llm=llm))

    assert harness.tool_calls[0][1]["kebutuhan"] == "pesan kue ulang tahun untuk Sabtu"


@pytest.mark.parametrize(
    ("tool", "args", "handoff"),
    [
        ("create_ticket", {"kebutuhan": "reservasi meja besok"}, "needs_staff_decision"),
        ("escalate", {"reason": "minta staf"}, "escalated"),
    ],
)
def test_successful_write_tool_hands_chat_to_staff_after_reply(tool, args, handoff):
    llm = ScriptedLLM(_calls((tool, args)), _text("Sudah saya teruskan ke tim."))
    harness = Harness(tool_result={"ok": True, "id": 9})

    result = harness.run(_event("tolong catat"), _registry(llm=llm))

    assert result.ok and result.handoff_reason == handoff
    assert harness.tool_calls[0][0] == tool


def test_tool_loop_is_bounded_and_last_round_forces_text():
    final = LLMResponse(text="Ini jawabannya.", tool_calls=[LLMToolCall(id="z", name="escalate", arguments={"reason": "x"})])
    llm = ScriptedLLM(*[_calls(("search_business_info", {"query": "menu"}))] * orch.MAX_TOOL_ROUNDS, final)
    harness = Harness()

    result = harness.run(_event("menu?"), _registry(llm=llm))

    assert result.ok and result.text == "Ini jawabannya."
    assert len(llm.requests) == orch.MAX_TOOL_ROUNDS + 1
    assert len(harness.tool_calls) == orch.MAX_TOOL_ROUNDS  # tool di putaran terakhir diabaikan
    assert [r.tool_choice for r in llm.requests] == ["auto"] * orch.MAX_TOOL_ROUNDS + ["none"]


def test_tool_executor_exception_is_reported_to_model_not_raised():
    llm = ScriptedLLM(_calls(("search_business_info", {"query": "menu"})), _text("Maaf, info belum tersedia."))

    async def boom(name, args):
        raise RuntimeError("db down")

    result = Harness().run(_event("menu?"), _registry(llm=llm), tool_executor=boom)

    assert result.ok
    assert "tool_failed" in next(m.content for m in llm.requests[1].messages if m.role == "tool")


# ---------------------------------------------------------------------------
# Kegagalan bertipe
# ---------------------------------------------------------------------------


def test_llm_not_configured_is_typed():
    result = Harness().run(_event("halo"), _registry())
    assert not result.ok and result.reason == "provider_not_configured"


def test_llm_error_and_empty_reply_are_typed():
    assert Harness().run(_event("halo"), _registry(llm=FailingLLM())).reason == "provider_error"
    assert Harness().run(_event("halo"), _registry(llm=ScriptedLLM(_text("  ")))).reason == "empty_reply"


def test_strict_standalone_unreadable_profile_hands_off_instead_of_generic_answer(monkeypatch):
    """Explicit ``standalone`` keeps the typed fail-closed handoff."""
    monkeypatch.setenv("AGENT_ORCHESTRATOR", "standalone")
    llm = ScriptedLLM(_text("jawaban generik"))

    def broken(tenant):
        raise LookupError("tenant not found")

    result = Harness().run(_event("halo"), _registry(llm=llm), profile_loader=broken)

    assert not result.ok and result.reason == "profile_unavailable"
    assert llm.requests == []


def test_auto_mode_without_a_profile_falls_back_to_neutral_turn_pipeline(monkeypatch):
    """Decision 3A: default ``auto`` degrades to run_turn instead of failing closed."""
    monkeypatch.delenv("AGENT_ORCHESTRATOR", raising=False)
    llm = ScriptedLLM(_text("jawaban netral dari pipeline"))

    def broken(tenant):
        raise LookupError("tenant not found")

    result = Harness().run(_event("halo"), _registry(llm=llm), profile_loader=broken)

    assert result.ok and result.text == "jawaban netral dari pipeline"
    # The fallback uses the neutral pipeline prompt, not a tenant persona.
    from src.pipeline.turn import DEFAULT_SYSTEM_PROMPT

    assert llm.requests[0].messages[0].content == DEFAULT_SYSTEM_PROMPT


def test_event_for_other_tenant_or_without_content_is_rejected():
    other = ChannelInboundEvent(
        channel="whatsapp", tenant_id="22222222-2222-2222-2222-222222222222", event_id="e",
        kind="message", sender=PEER, recipient="1", occurred_at=datetime.now(UTC), text="hai",
    )
    assert Harness().run(other, _registry(llm=StubLLMProvider())).reason == "chat_input_invalid"
    image = (MediaRef(kind="image", provider_id="img"),)
    assert Harness().run(_event(None, media=image), _registry(llm=StubLLMProvider())).reason == "empty_message"


# ---------------------------------------------------------------------------
# Voice note
# ---------------------------------------------------------------------------


def test_voice_note_without_stt_is_unsupported_media():
    harness = Harness()
    result = harness.run(_event(None, media=VOICE), _registry(llm=StubLLMProvider()))
    assert not result.ok and result.reason == "unsupported_media"
    assert harness.fetched == []  # tidak mengunduh bila STT tidak ada


def test_voice_note_is_transcribed_answered_and_spoken():
    llm = ScriptedLLM(_text("Kami buka sampai jam 10 malam."))
    harness = Harness()

    result = harness.run(
        _event(None, media=VOICE),
        _registry(llm=llm, stt=StubSTTProvider("buka sampai jam berapa?"), tts=StubTTSProvider()),
    )

    assert result.ok and result.text == "Kami buka sampai jam 10 malam."
    assert isinstance(result.audio, AudioClip) and result.audio.data
    assert harness.fetched[0].provider_id == "media-1"
    assert llm.requests[0].messages[-1].content == "buka sampai jam berapa?"
    assert harness.booking_calls[0].text == "buka sampai jam berapa?"


def test_voice_reply_is_fail_soft_and_skipped_for_links():
    stt = StubSTTProvider("minta link menu")
    failing = Harness().run(
        _event(None, media=VOICE), _registry(llm=ScriptedLLM(_text("Menu kami lengkap.")), stt=stt, tts=FailingTTS())
    )
    assert failing.ok and failing.text == "Menu kami lengkap." and getattr(failing, "audio", None) is None

    no_tts = Harness().run(_event(None, media=VOICE), _registry(llm=ScriptedLLM(_text("Siap.")), stt=stt))
    assert no_tts.ok and getattr(no_tts, "audio", None) is None

    linked = Harness().run(
        _event(None, media=VOICE),
        _registry(llm=ScriptedLLM(_text("Menu: https://contoh.id/menu")), stt=stt, tts=StubTTSProvider()),
    )
    assert linked.ok and getattr(linked, "audio", None) is None


def test_text_message_never_gets_voice_reply():
    result = Harness().run(
        _event("halo"), _registry(llm=ScriptedLLM(_text("Halo!")), stt=StubSTTProvider(), tts=StubTTSProvider())
    )
    assert result.ok and getattr(result, "audio", None) is None


def test_voice_note_download_and_transcript_failures_are_typed():
    async def no_media(tenant_id, media):
        from src.channels.base import ChannelSendError

        raise ChannelSendError("x", code="media_url_invalid")

    registry = _registry(llm=StubLLMProvider(), stt=StubSTTProvider(""))
    missing = Harness().run(_event(None, media=VOICE), registry, media_fetcher=no_media)
    assert missing.reason == "media_unavailable" and missing.detail == "media_url_invalid"
    assert Harness().run(_event(None, media=VOICE), registry).reason == "stt_empty"


def test_voice_note_booking_reply_keeps_offer_and_skips_llm():
    llm = ScriptedLLM(_text("tidak dipakai"))
    harness = Harness()
    harness.booking_result = AgentReply(True, text="Meja untuk 2 orang besok 19.00, lanjutkan?", booking_offer="offer-9")

    result = harness.run(
        _event(None, media=VOICE),
        _registry(llm=llm, stt=StubSTTProvider("reservasi besok jam 7"), tts=StubTTSProvider()),
    )

    assert result.ok and result.booking_offer == "offer-9" and result.audio is not None
    assert llm.requests == []


# ---------------------------------------------------------------------------
# Alur terbit
# ---------------------------------------------------------------------------


def _flow_config() -> dict:
    return {"flow": default_flow_for_vertical("restaurant")}


def test_flow_ask_is_answered_deterministically_without_llm():
    llm = ScriptedLLM(_text("tidak dipakai"))
    result = Harness(config=_flow_config()).run(_event("mau reservasi meja"), _registry(llm=llm))
    assert result.ok and result.text == "Untuk berapa orang?"
    assert llm.requests == []


def test_flow_capture_records_ticket_then_hands_off():
    rows = [
        {"direction": "inbound", "body": "Saya mau reservasi meja besok jam 7 malam untuk 4 orang atas nama Budi",
         "provider_message_id": "wamid.1", "status": "received"},
        {"direction": "outbound", "body": "Ada pilihan area, indoor atau outdoor?", "status": "read"},
    ]
    harness = Harness(rows=rows, config=_flow_config(), tool_result={"ok": True, "id": 41})

    result = harness.run(_event("indoor"), _registry(llm=ScriptedLLM()))

    assert result.ok and result.handoff_reason == "needs_staff_decision"
    assert "Reservasi meja" in result.text
    name, args, _ = harness.tool_calls[0]
    assert name == "create_ticket"
    assert args["nama"] == "Budi" and args["pax"] == 4 and args["__tenant_id__"] == TENANT
    assert "flow_need" not in args and "flow_fields" not in args


def test_flow_capture_ticket_failure_is_staff_handoff():
    rows = [
        {"direction": "inbound", "body": "Saya mau reservasi meja besok jam 7 malam untuk 4 orang atas nama Budi",
         "provider_message_id": "wamid.1", "status": "received"},
        {"direction": "outbound", "body": "Ada pilihan area, indoor atau outdoor?", "status": "read"},
    ]
    harness = Harness(rows=rows, config=_flow_config(), tool_result={"ok": False, "error": "db_unavailable"})
    result = harness.run(_event("indoor"), _registry(llm=ScriptedLLM()))
    assert not result.ok and result.reason == "ticket_failed"


def test_flow_handoff_acknowledges_and_hands_off():
    result = Harness(config=_flow_config()).run(
        _event("Saya mau reservasi meja besok jam 7 malam untuk 400 orang atas nama Budi"), _registry(llm=ScriptedLLM())
    )
    assert result.ok and result.handoff_reason == "workflow_handoff"


def test_tenant_without_flow_request_goes_to_llm_not_handoff():
    llm = ScriptedLLM(_text("Boleh, untuk berapa orang?"))
    result = Harness(config={}).run(_event("tolong reservasi meja besok"), _registry(llm=llm))
    assert result.ok and result.text == "Boleh, untuk berapa orang?"
    assert getattr(result, "handoff_reason", None) is None and len(llm.requests) == 1


def test_completed_capture_is_not_replayed_after_staff_hand_back():
    """Setelah staf mengembalikan chat ke AI, permintaan lama tidak dicatat ulang."""
    captured = [
        {"direction": "inbound", "body": "Saya mau reservasi meja besok jam 7 malam untuk 4 orang atas nama Budi",
         "provider_message_id": "wamid.1", "status": "received"},
        {"direction": "outbound", "sender": "ai", "body": "Ada pilihan area, indoor atau outdoor?", "status": "read"},
        {"direction": "inbound", "body": "indoor", "provider_message_id": "wamid.2", "status": "received"},
        {"direction": "outbound", "sender": "ai", "status": "read",
         "body": "Terima kasih, permintaan Reservasi meja sudah saya catat dan teruskan ke tim."},
        {"direction": "outbound", "sender": "staff", "body": "Sudah kami konfirmasi ya.", "status": "delivered"},
    ]
    hand_back = {"direction": "outbound", "sender": "system", "body": "", "status": "blocked"}

    # Tanpa penanda hand-back (chat belum kembali ke AI), Alur memang masih di capture.
    assert orch.history_turns(captured, "terima kasih", exclude_event_id="x", epoch_only=True)[0]["content"].startswith("Saya mau")

    llm = ScriptedLLM(_text("Sama-sama!"))
    harness = Harness(rows=[*captured, hand_back], config=_flow_config(), generation=2)
    result = harness.run(_event("terima kasih"), _registry(llm=llm))

    assert result.ok and result.text == "Sama-sama!"
    assert harness.tool_calls == [] and getattr(result, "handoff_reason", None) is None
    # Model tetap melihat riwayat sebelum hand-back sebagai konteks.
    assert any(m.content == "Sudah kami konfirmasi ya." for m in llm.requests[0].messages)
