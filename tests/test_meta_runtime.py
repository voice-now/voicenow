"""Pipeline runtime stateless: pesan selalu masuk Human Inbox, AI digerbangi usage."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from src.channels.base import ChannelSendResult
from src.channels.gate import GateDecision
from src.contracts.d24 import ChannelInboundEvent, UsageState

TENANT = "11111111-1111-1111-1111-111111111111"


def _event(event_id: str = "wamid.A", *, kind: str = "message", text: str | None = "halo") -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=event_id,
        kind=kind,  # type: ignore[arg-type]
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        text=text,
        raw={"provider_id": event_id},
    )


class _FakeAdapter:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.result: ChannelSendResult = ChannelSendResult.sent("wamid.OUT")

    async def send_text(self, binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        self.sent.append(
            {"binding": dict(binding), "to": to, "text": text, "key": idempotency_key}
        )
        return self.result


def _usage(balance: int = 1500, limit: int = 1500) -> UsageState:
    return UsageState(
        tenant_id=TENANT,
        balance=balance,
        limit_units=limit,
        used_units=max(0, limit - balance),
        concurrency_active=0,
        concurrency_cap=2,
    )


@pytest.fixture()
def pipeline(monkeypatch):
    """Runtime dengan adapter/inbox/ledger palsu; tanpa DB dan tanpa jaringan."""
    from src.channels import gate
    from src.control_plane import usage_limits as ledger
    from src import inbox_wa, meta_runtime, meta_voice

    state = {
        "stored": [],
        "replies": 0,
        "handoffs": [],
        "records": [],
        "charges": [],
        "replied": set(),
        "usage": _usage(),
    }

    adapter = _FakeAdapter()

    def record_inbound(tenant, *, event_id, sender, text, occurred_at=None, media=(), channel="whatsapp"):
        state["stored"].append({"event_id": event_id, "sender": sender, "text": text})
        return inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        )

    def record_ai_reply(tenant, *, conversation, text, inbound_event_id, provider_message_id, status="sent", provider_error=None, channel="whatsapp", booking_offer=None):
        state["records"].append(
            {"conversation": conversation, "text": text, "event": inbound_event_id, "status": status,
             "booking_offer": booking_offer, "provider_error": provider_error}
        )
        state["replied"].add(inbound_event_id)
        return {"id": "m1"}

    def record_chat_reply(tenant, reply_ref, *, metadata=None, occurred_at=None):
        state["charges"].append(reply_ref)
        return {"units": 1}

    async def reply_to_message(tenant, event):
        state["replies"] += 1
        return meta_voice.AgentReply(True, text="Halo, ada yang bisa dibantu?", conversation_id="conv-1")

    monkeypatch.setattr(inbox_wa, "record_inbound", record_inbound)
    monkeypatch.setattr(inbox_wa, "record_ai_reply", record_ai_reply)
    monkeypatch.setattr(
        inbox_wa, "has_ai_reply", lambda tenant, event_id, **kwargs: event_id in state["replied"]
    )
    monkeypatch.setattr(inbox_wa, "ai_allowed", lambda tenant, conversation, **kwargs: {"allowed": True, "reason": "ok", "window_open": True})
    monkeypatch.setattr(
        inbox_wa, "last_inbound_at", lambda tenant, conversation, **kwargs: datetime.now(timezone.utc)
    )
    monkeypatch.setattr(
        inbox_wa, "handoff", lambda tenant, conversation, reason, **kwargs: state["handoffs"].append(reason)
    )
    monkeypatch.setattr(meta_voice, "reply_to_message", reply_to_message)
    monkeypatch.setattr(ledger, "record_chat_reply", record_chat_reply)
    monkeypatch.setattr(ledger, "usage_state", lambda tenant: state["usage"])
    monkeypatch.setattr(ledger, "try_acquire_call", lambda *a, **k: True)
    monkeypatch.setattr(ledger, "alert_due", lambda tenant, threshold, cycle: False)
    monkeypatch.setattr(ledger, "current_cycle_key", lambda tenant: "cycle-1")
    monkeypatch.setattr(gate, "preflight", lambda tenant, call_id, **kwargs: GateDecision(True, "ok", _usage(), channel="whatsapp", alerts=()))
    monkeypatch.setattr(meta_runtime, "_binding", lambda tenant, *args: {"tenant_id": TENANT, "phone_number_id": "1234567890", "access_token": "tok"})
    monkeypatch.setattr(meta_runtime, "get_adapter", lambda kind: adapter)
    monkeypatch.setattr(meta_runtime, "_chat_access_denial", lambda tenant, channel="whatsapp": None)
    return state, adapter


def test_message_is_stored_before_ai_and_reply_is_charged_once(pipeline):
    state, adapter = pipeline
    from src import meta_runtime

    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert outcome.action == "ai_replied"
    assert outcome.units_charged == 1
    assert state["stored"][0]["event_id"] == "wamid.A"
    assert adapter.sent[0]["to"] == "628111222333"
    assert adapter.sent[0]["key"] == "wamid.A"
    assert state["charges"] == ["wamid.A"]


def test_same_inbound_message_id_debits_only_once(pipeline):
    state, adapter = pipeline
    from src import meta_runtime

    first = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    second = asyncio.run(meta_runtime.process_event(TENANT, _event()))

    assert first.units_charged == 1
    assert second.action == "stored" and second.reason == "already_replied"
    assert state["charges"] == ["wamid.A"]  # satu debit untuk satu pesan masuk
    assert len(adapter.sent) == 1  # tidak ada balasan ganda


def test_mismatched_event_tenant_cannot_write_inbox(pipeline):
    from src import meta_runtime

    state, adapter = pipeline
    other_tenant = "22222222-2222-4222-8222-222222222222"
    outcome = asyncio.run(meta_runtime.process_event(other_tenant, _event()))
    assert (outcome.action, outcome.reason) == ("denied", "tenant_mismatch")
    assert not state["stored"] and not adapter.sent


def test_rebound_number_during_reply_cannot_send_or_debit(pipeline, monkeypatch):
    from src import meta_runtime, meta_voice

    state, adapter = pipeline

    async def rebound(_tenant, _event):
        monkeypatch.setattr(meta_runtime, "_binding", lambda *_: {"phone_number_id": "1234567891"})
        return meta_voice.AgentReply(True, text="Balasan untuk nomor semula")

    monkeypatch.setattr(meta_voice, "reply_to_message", rebound)
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert (outcome.action, outcome.reason) == ("human_inbox", "channel_changed")
    assert state["handoffs"] == ["channel_changed"]
    assert not state["charges"] and not adapter.sent


def test_failed_meta_delivery_is_visible_to_staff(pipeline):
    from src import meta_runtime

    state, adapter = pipeline
    adapter.result = ChannelSendResult.failed("send rejected", error_code="provider_rejected")
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert outcome.action == "human_inbox"
    assert state["handoffs"] == ["provider_send_failed"]
    assert state["records"][0]["status"] == "failed"


@pytest.mark.parametrize("prefix", ["EAA", "EAG", "EAZ"])
def test_failed_ai_reply_provider_error_is_sanitized_and_bounded(pipeline, prefix):
    from src import meta_runtime
    from src.provider_errors import MAX_PROVIDER_ERROR_CHARS

    state, adapter = pipeline
    token = prefix + "a" * 220
    adapter.result = ChannelSendResult.failed(
        "131000: Business Account locked\n"
        f"verify_token=plainSecret Bearer eyJ.secret {token} " + "x" * 300
    )
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert outcome.action == "human_inbox"
    error = state["records"][0]["provider_error"]
    assert error is not None
    assert len(error) <= MAX_PROVIDER_ERROR_CHARS
    assert error.startswith("131000: Business Account locked")
    assert token not in error
    assert "plainSecret" not in error
    assert "eyJ.secret" not in error
    assert outcome.detail is not None
    assert len(outcome.detail) <= MAX_PROVIDER_ERROR_CHARS
    assert token not in outcome.detail
    assert "plainSecret" not in outcome.detail


def test_zero_balance_stops_ai_and_keeps_human_inbox_fallback(pipeline, monkeypatch):
    state, adapter = pipeline
    from src.channels import gate
    from src import meta_runtime

    state["usage"] = _usage(balance=0)
    monkeypatch.setattr(
        gate,
        "preflight",
        lambda tenant, call_id, **kwargs: GateDecision(
            False,
            "ai_paused_usage_limit",
            state["usage"],
            human_inbox_fallback=True,
            channel="whatsapp",
        ),
    )
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event("wamid.B")))
    assert outcome.action == "human_inbox"
    assert outcome.reason == "ai_paused_usage_limit"
    assert outcome.units_charged == 0
    assert state["stored"][0]["event_id"] == "wamid.B"  # pesan tetap tersimpan
    assert state["handoffs"] == ["ai_paused_usage_limit"]
    assert state["replies"] == 0 and adapter.sent == [] and state["charges"] == []


def test_ledger_unavailable_stops_ai(pipeline, monkeypatch):
    state, adapter = pipeline
    from src.channels import gate
    from src import meta_runtime

    monkeypatch.setattr(
        gate,
        "preflight",
        lambda tenant, call_id, **kwargs: GateDecision(
            False, "ledger_unavailable", None, human_inbox_fallback=True, channel="whatsapp"
        ),
    )
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event("wamid.C")))
    assert outcome.reason == "ledger_unavailable"
    assert state["replies"] == 0 and adapter.sent == []


def test_human_mode_or_opt_out_skips_ai(pipeline, monkeypatch):
    state, adapter = pipeline
    from src import inbox_wa, meta_runtime

    monkeypatch.setattr(inbox_wa, "ai_allowed", lambda tenant, conversation, **kwargs: {"allowed": False, "reason": "human_mode", "window_open": True})
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event("wamid.D")))
    assert outcome.action == "stored" and outcome.reason == "human_mode"
    assert state["replies"] == 0 and adapter.sent == []


def test_non_text_message_goes_to_staff(pipeline):
    state, adapter = pipeline
    from src import meta_runtime

    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event("wamid.E", text=None)))
    assert outcome.reason == "unsupported_media"
    assert state["handoffs"] == ["unsupported_media"]
    assert adapter.sent == []


def test_ai_seam_failure_hands_off_without_charge(pipeline, monkeypatch):
    state, adapter = pipeline
    from src import meta_runtime, meta_voice

    async def unavailable(tenant, event):
        return meta_voice.AgentReply(False, reason="seam_unavailable", detail="belum di-wire")

    monkeypatch.setattr(meta_voice, "reply_to_message", unavailable)
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event("wamid.F")))
    assert outcome.action == "human_inbox" and outcome.reason == "seam_unavailable"
    assert state["charges"] == [] and adapter.sent == []


def test_status_event_updates_receipt_only(monkeypatch):
    from src import inbox_wa, meta_runtime

    receipts: list[tuple] = []
    monkeypatch.setattr(inbox_wa, "mark_receipt", lambda tenant, pid, status: receipts.append((pid, status)) or 1)

    event = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="wamid.OUT:delivered",
        kind="status",
        sender="1234567890",
        recipient="628111222333",
        occurred_at=datetime.now(timezone.utc),
        text="delivered",
        raw={"provider_id": "wamid.OUT", "status": "delivered"},
    )
    outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    assert outcome.action == "receipt"
    assert receipts == [("wamid.OUT", "delivered")]


def test_inbox_store_failure_is_typed_not_raised(monkeypatch):
    from src import inbox_wa, meta_runtime

    def boom(*args, **kwargs):
        raise inbox_wa.InboxStoreUnavailable("down")

    monkeypatch.setattr(inbox_wa, "record_inbound", boom)
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event("wamid.G")))
    assert outcome.action == "failed" and outcome.reason == "inbox_unavailable"


def test_call_ended_releases_canonical_lease_without_provider_terminate(monkeypatch):
    from src import meta_runtime, meta_voice

    released: list[tuple] = []

    async def ended(*_args, **_kwargs):
        pytest.fail("Meta already ended the call")

    monkeypatch.setattr(meta_voice, "end_call", ended)
    monkeypatch.setattr(
        meta_runtime.gate, "release_call", lambda tenant, call_id: released.append((tenant, call_id))
    )
    event = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="call-1:terminate",
        kind="call_ended",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        raw={"call_id": "call-1"},
    )
    outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    assert outcome.action == "call_ended"
    assert released == [(TENANT, "call-1")]


@pytest.mark.parametrize("allowed", [True, False])
def test_call_started_does_not_reserve_or_report_connected_without_media(allowed, pipeline, monkeypatch):
    from src import meta_runtime, meta_voice

    _, adapter = pipeline
    admissions = []
    handoffs = []

    def preflight(tenant, call_id, **kwargs):
        admissions.append((tenant, call_id, kwargs))
        return GateDecision(allowed, "ok" if allowed else "ai_paused_usage_limit", _usage(), human_inbox_fallback=True)

    monkeypatch.setenv("META_CALLING_ENABLED", "1")
    monkeypatch.setattr(meta_runtime.gate, "preflight", preflight)
    monkeypatch.setattr(meta_runtime, "_binding", lambda *_: {"phone_number_id": "1234567890", "mode": "standard"})
    monkeypatch.setattr(meta_runtime, "_handoff_call", lambda *args: handoffs.append(args) or True, raising=False)
    meta_voice.register_starter(lambda *_: pytest.fail("a conversation ID cannot provide call audio"))
    event = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="call-2:connect",
        kind="call_started",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        raw={"call_id": "call-2"},
    )
    try:
        outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    finally:
        meta_voice.reset_seams()
    expected = "calling_unproven" if allowed else "ai_paused_usage_limit"
    assert (outcome.action, outcome.reason) == ("staff_ticket", expected)
    assert meta_runtime.calling_unproven() is True
    assert admissions == [(TENANT, "call-2", {"channel": "whatsapp", "reserve_call": False})]
    assert handoffs == [(TENANT, event, "call-2", expected)] and not adapter.sent


def test_call_started_uses_explicit_loopback_transport_before_ticket(pipeline, monkeypatch):
    from src import meta_runtime, meta_voice
    from src.media.local_call import LocalCallResult
    from src.providers.base import AudioClip

    _, adapter = pipeline
    admissions = []

    def preflight(tenant, call_id, **kwargs):
        admissions.append((tenant, call_id, kwargs))
        return GateDecision(True, "ok", _usage(), human_inbox_fallback=True)

    class Loopback:
        mode = "realtime"
        ready = True
        calls = []

        async def run(self, tenant_id, event):
            self.calls.append((tenant_id, event))
            return LocalCallResult(
                True,
                self.mode,
                "ok",
                audio=AudioClip(data=b"out", mime="audio/pcm"),
            )

    loopback = Loopback()
    monkeypatch.setattr(meta_runtime.gate, "preflight", preflight)
    monkeypatch.setattr(meta_runtime, "_binding", lambda *_: {"phone_number_id": "1234567890", "mode": "standard"})
    monkeypatch.setattr(
        meta_runtime,
        "_handoff_call",
        lambda *args: pytest.fail("a completed loopback call must not write a missed-call ticket"),
    )
    meta_voice.register_local_call_transport(loopback)
    event = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="call-loopback:connect",
        kind="call_started",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        raw={"call_id": "call-loopback"},
    )
    try:
        outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    finally:
        meta_voice.reset_seams()
    assert (outcome.action, outcome.reason, outcome.detail) == (
        "local_call",
        "completed",
        "realtime",
    )
    assert loopback.calls == [(TENANT, event)]
    assert admissions == [(TENANT, "call-loopback", {"channel": "whatsapp", "reserve_call": False})]
    assert not adapter.sent


def test_call_entry_runs_actual_loopback_cascade_transport(pipeline, monkeypatch):
    from src import meta_runtime, meta_voice
    from src.media.local_loopback import LoopbackCallTransport
    from src.providers.base import AudioClip
    from src.providers.registry import ProviderRegistry
    from src.providers.stub import StubLLMProvider, StubSTTProvider, StubTTSProvider

    registry = ProviderRegistry(environ={})
    registry.bind("stt", StubSTTProvider(text="fixture utterance"))
    registry.bind("llm", StubLLMProvider(echo="fixture reply"))
    registry.bind("tts", StubTTSProvider())
    transport = LoopbackCallTransport(
        mode="cascade",
        input_audio=AudioClip(data=b"fixture-audio", mime="audio/pcm", sample_rate=16_000),
        registry=registry,
        max_buffer_bytes=100_000,
    )
    monkeypatch.setattr(
        meta_runtime.gate,
        "preflight",
        lambda *a, **k: GateDecision(True, "ok", _usage(), human_inbox_fallback=True),
    )
    monkeypatch.setattr(meta_runtime, "_binding", lambda *_: {"phone_number_id": "1234567890", "mode": "standard"})
    monkeypatch.setattr(
        meta_runtime,
        "_handoff_call",
        lambda *args: pytest.fail("a completed local cascade must not write a ticket"),
    )
    meta_voice.register_local_call_transport(transport)
    event = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="call-cascade:connect",
        kind="call_started",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        raw={"call_id": "call-cascade"},
    )
    try:
        outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    finally:
        meta_voice.reset_seams()
    assert (outcome.action, outcome.reason, outcome.detail) == (
        "local_call",
        "completed",
        "cascade",
    )


@pytest.mark.parametrize(
    ("ready", "result", "expected_reason"),
    [
        (False, None, "local_loopback_unavailable"),
        (True, "failed", "realtime_no_audio"),
    ],
)
def test_call_started_falls_back_to_ticket_when_loopback_unavailable_or_fails(
    pipeline, monkeypatch, ready, result, expected_reason
):
    from src import meta_runtime, meta_voice
    from src.media.local_call import LocalCallResult

    handoffs = []

    class Loopback:
        mode = "realtime"

        def __init__(self):
            self.ready = ready
            self.calls = []

        async def run(self, tenant_id, event):
            self.calls.append((tenant_id, event))
            if result == "failed":
                return LocalCallResult(False, self.mode, "realtime_no_audio")
            raise AssertionError("unready transport must not run")

    loopback = Loopback()
    monkeypatch.setattr(
        meta_runtime.gate,
        "preflight",
        lambda *a, **k: GateDecision(True, "ok", _usage(), human_inbox_fallback=True),
    )
    monkeypatch.setattr(meta_runtime, "_binding", lambda *_: {"phone_number_id": "1234567890", "mode": "standard"})
    monkeypatch.setattr(
        meta_runtime,
        "_handoff_call",
        lambda *args: handoffs.append(args) or True,
    )
    meta_voice.register_local_call_transport(loopback)
    event = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id=f"call-{expected_reason}:connect",
        kind="call_started",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        raw={"call_id": f"call-{expected_reason}"},
    )
    try:
        outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    finally:
        meta_voice.reset_seams()
    assert (outcome.action, outcome.reason) == ("staff_ticket", expected_reason)
    assert handoffs and handoffs[0][0:4] == (TENANT, event, event.raw["call_id"], expected_reason)
    if ready:
        assert loopback.calls == [(TENANT, event)]
    else:
        assert loopback.calls == []


@pytest.mark.parametrize(("mode", "phone", "reason"), [
    ("coexistence", "1234567890", "calling_requires_standard"),
    ("standard", "1234567891", "channel_changed"),
])
def test_invalid_call_binding_is_denied_before_usage_check(mode, phone, reason, pipeline, monkeypatch):
    from dataclasses import replace
    from src import meta_runtime

    monkeypatch.setenv("META_CALLING_ENABLED", "1")
    monkeypatch.setattr(meta_runtime, "_binding", lambda *_: {"phone_number_id": phone, "mode": mode})
    monkeypatch.setattr(meta_runtime.gate, "preflight", lambda *a, **k: pytest.fail("unexpected usage admission"))
    event = replace(_event(kind="call_started", text=None), raw={"call_id": "call-3"})
    outcome = asyncio.run(meta_runtime.process_event(TENANT, event))
    assert (outcome.action, outcome.reason) == ("denied", reason)


def test_conversation_for_normalizes_numbers():
    from src.meta_runtime import conversation_for

    assert conversation_for("+62 811-2223-3344") == "6281122233344"
    assert conversation_for("opaque:peer") == "meta:opaque:peer"


def test_managed_and_writer_are_official_only(monkeypatch):
    from src import meta_runtime

    monkeypatch.setattr(meta_runtime, "managed", lambda tenant: True)
    assert meta_runtime.writer(TENANT) == "official"

    monkeypatch.setattr(meta_runtime, "managed", lambda tenant: False)
    assert meta_runtime.writer(TENANT) is None


def test_no_legacy_container_symbols_remain():
    from src import meta_runtime

    for attr in ("ingest_message", "dispatch", "dispatch_tickets", "receipt", "verified_contact"):
        assert not hasattr(meta_runtime, attr), f"{attr} seharusnya sudah dihapus"

def test_chat_without_inbox_access_goes_to_staff(pipeline, monkeypatch):
    state, adapter = pipeline
    from src import meta_runtime

    monkeypatch.setattr(meta_runtime, "_chat_access_denial", lambda tenant, channel="whatsapp": "not_entitled")
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert (outcome.action, outcome.reason) == ("human_inbox", "not_entitled")
    assert not state["replies"] and not state["charges"] and not adapter.sent


def test_staff_can_take_over_during_elevenlabs_chat(pipeline, monkeypatch):
    state, adapter = pipeline
    from src import inbox_wa, meta_runtime

    observations = iter([
        {"allowed": True, "reason": "ok", "window_open": True},
        {"allowed": False, "reason": "human_mode", "window_open": True},
    ])

    def observe(_tenant, _conversation, *, expected_generation, **kwargs):
        assert expected_generation == 0  # Generation saved with the inbound message.
        return next(observations)

    monkeypatch.setattr(inbox_wa, "ai_allowed", observe)
    outcome = asyncio.run(meta_runtime.process_event(TENANT, _event()))
    assert state["replies"] == 1
    assert (outcome.action, outcome.reason) == ("stored", "human_mode")
    assert not state["charges"] and not adapter.sent
