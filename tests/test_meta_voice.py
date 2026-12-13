"""Voice seam + Meta call control (fail-closed, no network)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from src.contracts.d24 import ChannelInboundEvent
from src import meta_voice
from src.media.local_call import LocalCallResult

TENANT = "11111111-1111-1111-1111-111111111111"


def _event(kind: str = "message") -> ChannelInboundEvent:
    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="wamid.A" if kind == "message" else "call-1:connect",
        kind=kind,  # type: ignore[arg-type]
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        text="halo" if kind == "message" else None,
    )


@pytest.fixture(autouse=True)
def _clean_seams():
    meta_voice.reset_seams()
    yield
    meta_voice.reset_seams()


def test_seam_unavailable_is_typed_not_import_error(monkeypatch):
    from src.providers.registry import reset_registry

    reset_registry()
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "QWEN_BASE_URL", "QWEN_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    start = asyncio.run(meta_voice.start_conversation(TENANT, _event()))
    assert start.ok is False and start.reason == "seam_unavailable"

    reply = asyncio.run(meta_voice.reply_to_message(TENANT, _event()))
    assert reply.ok is False and reply.reason == "seam_unavailable"

    status = meta_voice.seam_status()
    assert status["conversation_starter"] is False
    assert status["message_replier"] is False


def test_registered_starter_and_replier_are_used():
    calls: list[tuple] = []

    def starter(tenant, event):
        calls.append(("start", tenant))
        return {"conversation_id": "conv-1", "agent_id": "agent-9"}

    async def replier(tenant, event):
        calls.append(("reply", tenant))
        return {"text": "  Halo, ada yang bisa dibantu?  ", "conversation_id": "conv-1"}

    meta_voice.register_starter(starter)
    meta_voice.register_replier(replier)

    start = asyncio.run(meta_voice.start_conversation(TENANT, _event()))
    assert start.ok is True and start.conversation_id == "conv-1"
    reply = asyncio.run(meta_voice.reply_to_message(TENANT, _event()))
    assert reply.ok is True and reply.text == "Halo, ada yang bisa dibantu?"
    assert calls == [("start", TENANT), ("reply", TENANT)]


def test_seam_exception_becomes_agent_error():
    def boom(tenant, event):
        raise RuntimeError("vendor down")

    meta_voice.register_starter(boom)
    start = asyncio.run(meta_voice.start_conversation(TENANT, _event()))
    assert start.ok is False and start.reason == "agent_error"
    assert start.detail == "RuntimeError"


def test_empty_reply_is_not_claimed():
    meta_voice.register_replier(lambda tenant, event: {"text": "   "})
    reply = asyncio.run(meta_voice.reply_to_message(TENANT, _event()))
    assert reply.ok is False and reply.reason == "empty_reply"


def test_unknown_seam_shape_is_invalid():
    meta_voice.register_starter(lambda tenant, event: object())
    start = asyncio.run(meta_voice.start_conversation(TENANT, _event()))
    assert start.reason == "seam_invalid"


def test_channel_mismatch_rejected():
    meta_voice.register_starter(lambda tenant, event: {"conversation_id": "c"})
    start = asyncio.run(
        meta_voice.start_conversation(TENANT, _event(), channel="whatsapp")
    )
    assert start.ok is True

    mislabeled = ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="x",
        kind="message",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
    )
    start = asyncio.run(
        meta_voice.start_conversation(TENANT, mislabeled, channel="messenger")
    )
    assert start.ok is False and start.reason == "channel_mismatch"


def test_calling_status_never_claims_proof(monkeypatch):
    monkeypatch.delenv("META_CALLING_ENABLED", raising=False)
    status = meta_voice.calling_status()
    assert status["proven"] is False
    assert status["enabled_by_env"] is False
    assert status["blocked_error"] == {"code": 138015, "subcode": 2593145}
    assert status["blocked_error_observed_at"] == "2026-11-28"
    assert status["reason"] == "media_bridge_unavailable"


def test_calling_status_separates_loopback_from_live_meta(monkeypatch):
    monkeypatch.delenv("META_CALLING_ENABLED", raising=False)

    class Loopback:
        mode = "cascade"
        ready = True

        async def run(self, tenant_id, event):
            return LocalCallResult(True, self.mode, "ok")

    meta_voice.register_local_call_transport(Loopback())
    status = meta_voice.calling_status()
    assert status["proven"] is False
    assert status["media_bridge"] == "not_implemented"
    assert status["local_loopback"] == {
        "registered": True,
        "ready": True,
        "mode": "cascade",
    }
    assert status["live_meta"] == {
        "enabled_by_env": False,
        "proven": False,
        "ready": False,
        "media_bridge": "not_implemented",
        "blocker": "webrtc_transport_unavailable",
    }

    meta_voice.reset_local_call_transport()
    assert meta_voice.calling_status()["local_loopback"] == {
        "registered": False,
        "ready": False,
        "mode": None,
    }


def test_local_loopback_never_enables_live_meta_accept(monkeypatch):
    class Loopback:
        mode = "realtime"
        ready = True

        async def run(self, tenant_id, event):
            return LocalCallResult(True, self.mode, "ok")

    monkeypatch.setenv("META_CALLING_ENABLED", "1")
    meta_voice.register_local_call_transport(Loopback())
    monkeypatch.setattr(meta_voice, "get_adapter", lambda _: pytest.fail("unexpected provider transport"))
    result = asyncio.run(meta_voice.answer_call(TENANT, "call-1", sdp_answer="v=0"))
    assert result.status == "not_enabled"
    start = asyncio.run(meta_voice.start_call_conversation(TENANT, _event("call_started")))
    assert start.ok is False and start.reason == "calling_unproven"
    status = meta_voice.calling_status()
    assert status["local_loopback"] == {
        "registered": True,
        "ready": True,
        "mode": "realtime",
    }
    assert status["live_meta"]["ready"] is False
    assert status["live_meta"]["proven"] is False


def test_local_loopback_result_cannot_silently_switch_mode():
    class WrongMode:
        mode = "realtime"
        ready = True

        async def run(self, tenant_id, event):
            return LocalCallResult(True, "cascade", "ok")

    meta_voice.register_local_call_transport(WrongMode())
    result = asyncio.run(meta_voice.run_local_call(TENANT, _event("call_started")))
    assert result.ok is False
    assert result.mode == "realtime"
    assert result.reason == "local_mode_mismatch"


def test_local_loopback_success_requires_audio():
    class NoAudio:
        mode = "realtime"
        ready = True

        async def run(self, tenant_id, event):
            return LocalCallResult(True, self.mode, "ok")

    meta_voice.register_local_call_transport(NoAudio())
    result = asyncio.run(meta_voice.run_local_call(TENANT, _event("call_started")))
    assert result.ok is False
    assert result.reason == "local_no_audio"


def test_call_conversation_fails_closed_until_calling_enabled(monkeypatch):
    monkeypatch.delenv("META_CALLING_ENABLED", raising=False)
    meta_voice.register_starter(lambda tenant, event: {"conversation_id": "c"})
    start = asyncio.run(meta_voice.start_call_conversation(TENANT, _event("call_started")))
    assert start.ok is False and start.reason == "calling_unproven"


def test_call_enable_flag_cannot_start_audio_or_forward_accept(monkeypatch):
    from src import meta_actions

    monkeypatch.setenv("META_CALLING_ENABLED", "1")
    meta_voice.register_starter(lambda *_: {"conversation_id": "scripted-session"})
    start = asyncio.run(meta_voice.start_call_conversation(TENANT, _event("call_started")))
    assert start.ok is False and start.reason == "calling_unproven"
    monkeypatch.setattr(meta_voice, "get_adapter", lambda _: pytest.fail("unexpected provider transport"))
    result = asyncio.run(meta_voice.answer_call(TENANT, "call-1", sdp_answer="v=0"))
    assert result.status == "not_enabled"
    response = asyncio.run(meta_actions.send_action(meta_actions.MetaAction(
        tenant_id=TENANT, operation="pre_accept", intent_id="fixture-1", to="12025550120",
        call_id="call-1", sdp="v=0",
    )))
    assert response["status"] == "failed" and response["reason"] == "media_bridge_unavailable"


def test_call_conversation_rejects_non_call_event():
    start = asyncio.run(meta_voice.start_call_conversation(TENANT, _event("message")))
    assert start.ok is False and start.reason == "not_a_call"


def test_answer_call_without_binding_is_not_enabled(monkeypatch):
    from src import meta_channel

    monkeypatch.setattr(meta_channel, "binding_for_tenant", lambda tenant: None)
    result = asyncio.run(meta_voice.answer_call(TENANT, "call-1", sdp_answer="v=0"))
    assert result.status == "not_enabled"


def test_end_call_without_binding_is_not_enabled(monkeypatch):
    from src import meta_channel

    monkeypatch.setattr(meta_channel, "binding_for_tenant", lambda tenant: None)
    result = asyncio.run(meta_voice.end_call(TENANT, "call-1"))
    assert result.status == "not_enabled"
