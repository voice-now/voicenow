"""Kontrak dasar `ChannelAdapter` — tipe hasil kirim/parse tanpa I/O jaringan."""

from __future__ import annotations

import asyncio

import pytest

from src.channels.base import (
    ChannelAdapter,
    ChannelNotEnabled,
    ChannelSendResult,
    ContactRef,
    InboundParse,
    PendingField,
    header_value,
    media_kind_of,
    dedupe_events,
)
from src.contracts.d24 import CHANNEL_CAPABILITIES, ChannelInboundEvent, MediaRef


def _event(event_id: str = "wamid.1", kind: str = "message") -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id="11111111-1111-1111-1111-111111111111",
        event_id=event_id,
        kind=kind,  # type: ignore[arg-type]
        sender="628111222333",
        recipient="123",
        occurred_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
        text="halo",
    )


def test_send_result_variants():
    sent = ChannelSendResult.sent("wamid.out")
    assert sent.ok and sent.status == "sent" and sent.provider_message_id == "wamid.out"

    template = ChannelSendResult.template_required("di luar jendela")
    assert not template.ok and template.status == "template_required"
    assert template.error_code == "template_required"

    disabled = ChannelSendResult.not_enabled("belum siap")
    assert disabled.status == "not_enabled"

    failed = ChannelSendResult.failed("boom", error_code="500", retryable=True)
    assert failed.retryable and failed.error_code == "500"
    assert failed.to_payload()["retryable"] is True


def test_header_value_is_case_insensitive_and_safe():
    assert header_value({"X-Hub-Signature-256": "abc"}, "x-hub-signature-256") == "abc"
    assert header_value({"x-hub-signature-256": "abc"}, "X-Hub-Signature-256") == "abc"
    assert header_value({}, "X-Hub-Signature-256") == ""
    assert header_value({"other": "1"}, "X-Hub-Signature-256") == ""
    # Nilai non-string tidak pernah dikembalikan sebagai header.
    assert header_value({"x": 1}, "x") == ""  # type: ignore[dict-item]


def test_inbound_parse_typed_pending_and_contacts():
    parse = InboundParse(
        events=(_event(),),
        pending=(PendingField(field="history", reason="tech_provider_review"),),
        unsupported=("field:baru",),
        contacts=(ContactRef(wa_id="628111", name="Budi"),),
    )
    assert parse
    assert parse.event_list()[0].event_id == "wamid.1"
    assert parse.pending_payload() == [
        {"field": "history", "reason": "tech_provider_review", "detail": ""}
    ]
    assert not InboundParse()


def test_dedupe_events_keeps_first_occurrence():
    events = [_event("a"), _event("a"), _event("b")]
    assert [e.event_id for e in dedupe_events(events)] == ["a", "b"]


def test_media_kind_mapping_only_known_kinds():
    assert media_kind_of("image") == "image"
    assert media_kind_of("AUDIO") == "audio"
    assert media_kind_of("contacts") == "unknown"
    assert media_kind_of(None) == "unknown"


def test_base_adapter_defaults_and_call_hooks():
    class Minimal(ChannelAdapter):
        kind = "whatsapp"

        def verify_signature(self, headers, raw_body):  # noqa: D102 - kontrak minimal
            return False

        def parse(self, payload, *, tenant_id):  # noqa: D102
            return InboundParse(events=())

        async def send_text(self, binding, to, text, **kwargs):  # noqa: D102
            return ChannelSendResult.sent("x")

    adapter = Minimal()
    assert adapter.capabilities() == CHANNEL_CAPABILITIES["whatsapp"]
    assert adapter.active is True
    assert adapter.parse_inbound({}, tenant_id="t") == []
    # Kanal tanpa kemampuan panggilan: hasil bertipe, bukan exception.
    result = asyncio.run(adapter.answer_call({"tenant_id": "t"}, "call-1"))
    assert result.ok is False and result.error_code == "call_unsupported"
    # Resolusi tenant default hanya dari binding dict.
    assert adapter.resolve_tenant({"tenant_id": "t"}) == "t"
    assert adapter.resolve_tenant("abc") is None


def test_disabled_stub_raises_typed_error():
    from src.channels.messenger import MessengerAdapter

    adapter = MessengerAdapter()
    assert adapter.capabilities().active is False
    with pytest.raises(ChannelNotEnabled) as exc:
        adapter.parse_inbound({}, tenant_id="t")
    assert exc.value.kind == "messenger"
    with pytest.raises(ChannelNotEnabled):
        asyncio.run(adapter.send_text({"tenant_id": "t"}, "628111", "halo"))
    assert adapter.verify_signature({}, b"{}") is False
    assert adapter.resolve_tenant("628111") is None


def test_media_ref_contract_roundtrip():
    ref = MediaRef(kind="image", mime_type="image/jpeg", provider_id="m1", caption="bukti")
    assert ref.kind == "image" and ref.caption == "bukti"
