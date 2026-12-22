"""Human Inbox stateless: penyimpanan Supabase, jendela 24 jam, dan opt-out.

Semua akses DB di-patch (`_query`/`_json`/`_existing_outbound`); tidak ada
jaringan, tidak ada SQLite, tidak ada Playwright.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from src import inbox_wa

TENANT = "11111111-1111-1111-1111-111111111111"


def _iso(hours_ago: float = 1.0) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


# ---------------------------------------------------------------------------
# Helper murni
# ---------------------------------------------------------------------------


def test_conversation_id_prefers_digits():
    assert inbox_wa.conversation_id_of("+62 812-3456-7890") == "6281234567890"
    assert inbox_wa.conversation_id_of("opaque-id") == "opaque-id"
    assert inbox_wa.conversation_id_of("") == ""


def test_literal_and_jsonb_are_escaped_by_hex():
    sql = inbox_wa.literal("a'b")
    assert sql.startswith("convert_from(decode('")
    assert bytes.fromhex(sql.split("'")[1]).decode() == "a'b"
    assert inbox_wa.jsonb({"a": 1}).endswith("::jsonb")


def test_tenant_uuid_required():
    with pytest.raises(inbox_wa.InboxError):
        inbox_wa.tenant_uuid("bukan-uuid")


# ---------------------------------------------------------------------------
# record_inbound
# ---------------------------------------------------------------------------


def _capture(monkeypatch):
    captured: dict[str, str] = {}

    def fake_json(sql, default):
        captured["sql"] = sql
        return {"mode": "ai", "generation": 3, "opted_out": False, "stored": True}

    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    return captured


def test_record_inbound_is_tenant_scoped_and_idempotent(monkeypatch):
    captured = _capture(monkeypatch)
    record = inbox_wa.record_inbound(
        TENANT, event_id="wamid.A", sender="628111222333", text="halo"
    )
    sql = captured["sql"]
    assert record.stored is True and record.duplicate is False
    assert f"'{TENANT}'" in sql
    assert "ON CONFLICT (tenant_id,channel,idempotency_key) DO NOTHING" in sql
    assert "greatest(" in sql  # last_inbound_at/last_message_at tidak pernah mundur
    # Literal hex untuk idempotensi memuat "in:wamid.A".
    assert "in:wamid.A".encode().hex() in sql


def test_record_inbound_marks_stop_as_opt_out(monkeypatch):
    captured = _capture(monkeypatch)
    record = inbox_wa.record_inbound(TENANT, event_id="wamid.S", sender="628111", text="STOP")
    assert record.opted_out is True
    assert record.motif == "opt_out"
    # Mode thread dipaksa human saat opt-out.
    assert "WHEN excluded.opted_out THEN 'human'" in captured["sql"]
    assert "state = CASE" in captured["sql"]


def test_record_inbound_requires_event_id():
    with pytest.raises(inbox_wa.InboxError):
        inbox_wa.record_inbound(TENANT, event_id="", sender="628111", text="halo")


# ---------------------------------------------------------------------------
# ai_allowed
# ---------------------------------------------------------------------------


def _thread(monkeypatch, **overrides):
    base = {
        "conversation_id": "628111222333",
        "mode": "ai",
        "generation": 1,
        "ai_disabled": False,
        "opted_out": False,
        "last_inbound_at": _iso(1),
    }
    base.update(overrides)
    monkeypatch.setattr(inbox_wa, "thread", lambda tenant, conversation, channel="whatsapp": base)


def test_ai_allowed_when_window_open(monkeypatch):
    _thread(monkeypatch)
    allowed = inbox_wa.ai_allowed(TENANT, "628111222333")
    assert allowed == {"allowed": True, "reason": "ok", "window_open": True}


def test_ai_denies_reply_when_thread_generation_changed(monkeypatch):
    _thread(monkeypatch)
    allowed = inbox_wa.ai_allowed(TENANT, "628111222333", expected_generation=1)
    stale = inbox_wa.ai_allowed(TENANT, "628111222333", expected_generation=0)
    assert allowed == {"allowed": True, "reason": "ok", "window_open": True}
    assert stale == {"allowed": False, "reason": "ownership_changed", "window_open": True}


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"opted_out": True}, "opted_out"),
        ({"ai_disabled": True}, "ai_disabled"),
        ({"mode": "human"}, "human_mode"),
        ({"last_inbound_at": _iso(30)}, "window_closed"),
    ],
)
def test_ai_blocked_reasons(monkeypatch, overrides, reason):
    _thread(monkeypatch, **overrides)
    allowed = inbox_wa.ai_allowed(TENANT, "628111222333")
    assert allowed["allowed"] is False and allowed["reason"] == reason


def test_ai_blocked_when_thread_unknown(monkeypatch):
    monkeypatch.setattr(inbox_wa, "thread", lambda *a, **k: None)
    assert inbox_wa.ai_allowed(TENANT, "628111")["reason"] == "thread_unknown"


# ---------------------------------------------------------------------------
# set_mode / handoff / ai switch
# ---------------------------------------------------------------------------


def test_set_mode_bumps_generation_and_fences(monkeypatch):
    captured: list[str] = []

    def fake_json(sql, default):
        captured.append(sql)
        return {"mode": "human", "state": "human", "generation": 2, "handoff_reason": "staff_takeover"}

    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda *a, **k: {
            "conversation_id": "628111",
            "channel": "whatsapp",
            "mode": "ai",
            "state": "ai_handling",
            "generation": 1,
            "opted_out": False,
            "handoff_reason": None,
            "assignee_id": None,
        },
    )
    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    monkeypatch.setattr(inbox_wa, "record_outbound", lambda *a, **k: {"id": "m1"})
    row = inbox_wa.set_mode(
        TENANT, "628111", "human", actor_id="owner-1", reason="staff_takeover"
    )
    assert row["mode"] == "human" and row["state"] == "human" and row["generation"] == 2
    sql = captured[0]
    assert "generation=t.generation+1" in sql
    assert f"'{TENANT}'" in sql
    assert "state=" in sql


def test_set_mode_to_ai_is_blocked_for_opted_out(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda *a, **k: {
            "conversation_id": "628111",
            "channel": "whatsapp",
            "mode": "human",
            "state": "human",
            "generation": 2,
            "opted_out": True,
            "handoff_reason": None,
            "assignee_id": None,
        },
    )
    monkeypatch.setattr(inbox_wa, "_json", lambda sql, default: None)
    with pytest.raises(inbox_wa.InboxError):
        inbox_wa.set_mode(TENANT, "628111", "ai")


def test_handoff_sets_needs_human(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(
        inbox_wa,
        "set_state",
        lambda tenant, conversation, state, **kwargs: calls.append({"state": state, **kwargs})
        or {"mode": "human", "state": state, "generation": 1},
    )
    inbox_wa.handoff(TENANT, "628111", "ai_paused_usage_limit")
    assert calls[0]["state"] == "needs_human"
    assert calls[0]["reason"] == "ai_paused_usage_limit"


def test_set_ai_disabled_updates_flag(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "_json",
        lambda sql, default: {"conversation_id": "628111", "ai_disabled": True},
    )
    row = inbox_wa.set_ai_disabled(TENANT, "628111", True)
    assert row["ai_disabled"] is True


def test_list_threads_can_read_every_channel(monkeypatch):
    captured: list[str] = []

    def fake(sql, default):
        captured.append(sql)
        return []

    monkeypatch.setattr(inbox_wa, "_json", fake)
    inbox_wa.list_threads(TENANT, channel=None)
    assert "t.channel=" not in captured[0]
    # A channel-scoped read keeps its filter (the web chat console relies on it).
    inbox_wa.list_threads(TENANT, channel="webchat")
    assert "webchat".encode().hex() in captured[1]


def test_set_state_persists_state_assignee_and_waiting_clock(monkeypatch):
    captured: list[str] = []
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda *a, **k: {
            "conversation_id": "site-local:" + "c" * 20,
            "channel": "webchat",
            "mode": "ai",
            "state": "ai_handling",
            "generation": 1,
            "opted_out": False,
            "handoff_reason": None,
            "assignee_id": None,
        },
    )

    def fake(sql, default):
        captured.append(sql)
        return {
            "conversation_id": "site-local:" + "c" * 20,
            "channel": "webchat",
            "mode": "human",
            "state": "human",
            "generation": 2,
            "assignee_id": "11111111-1111-4111-8111-111111111111",
        }

    monkeypatch.setattr(inbox_wa, "_json", fake)
    monkeypatch.setattr(inbox_wa, "record_outbound", lambda *a, **k: {"id": "m1"})
    row = inbox_wa.assign(
        TENANT,
        "site-local:" + "c" * 20,
        "11111111-1111-4111-8111-111111111111",
        actor_id="11111111-1111-4111-8111-111111111111",
        channel="webchat",
    )
    assert row["state"] == "human"
    sql = captured[0]
    assert "state=" in sql and "assignee_id=" in sql
    assert "waiting_since=now()" in sql
    assert "generation=t.generation+1" in sql


def test_readiness_any_prefers_a_first_class_channel(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "readiness",
        lambda tenant, *, channel="whatsapp": (channel == "webchat", "ready" if channel == "webchat" else "channel_unbound"),
    )
    ready, reason, channels = inbox_wa.readiness_any(TENANT)
    assert ready is True and reason == "ready" and channels == ("webchat",)


def test_readiness_any_reports_channel_unbound_only_without_a_channel(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "readiness",
        lambda tenant, *, channel="whatsapp": (False, "channel_unbound"),
    )
    assert inbox_wa.readiness_any(TENANT) == (False, "channel_unbound", ())


def test_closed_thread_reopens_for_ai_on_a_new_message(monkeypatch):
    captured: list[str] = []

    def fake(sql, default):
        captured.append(sql)
        return {"mode": "ai", "generation": 1, "opted_out": False, "stored": True}

    monkeypatch.setattr(inbox_wa, "_json", fake)
    inbox_wa.record_inbound(
        TENANT, event_id="evt-1", sender="site-local:" + "c" * 20, text="hello", channel="webchat"
    )
    sql = captured[0]
    assert "t.state = 'closed' AND t.assignee_id IS NULL THEN 'ai'" in sql
    assert "closed_at = NULL" in sql


# ---------------------------------------------------------------------------
# send_staff_reply
# ---------------------------------------------------------------------------


def _prepare_send(
    monkeypatch, *, last_inbound_at=None, opted_out=False, prior=None, sent=None, fake_adapter=True
):
    state = {"recorded": [], "sent": sent or []}
    monkeypatch.setattr(inbox_wa, "_existing_outbound", lambda tid, key, channel="whatsapp": prior)
    monkeypatch.setattr(
        inbox_wa,
        "thread",
        lambda tenant, conversation, channel="whatsapp": {
            "conversation_id": conversation,
            "mode": "human",
            "generation": 2,
            "opted_out": opted_out,
            "last_inbound_at": last_inbound_at,
        },
    )
    monkeypatch.setattr(
        inbox_wa,
        "record_outbound",
        lambda tenant, **kwargs: state["recorded"].append(kwargs) or {"id": "msg-1", "created_at": None},
    )

    async def fake_send(binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        state["sent"].append({"to": to, "text": text, "key": idempotency_key})
        from src.channels.base import ChannelSendResult

        return ChannelSendResult.sent("wamid.OUT")

    import src.channels.whatsapp_meta as wa

    if fake_adapter:
        monkeypatch.setattr(wa, "send_text", fake_send)
    from src import meta_channel

    monkeypatch.setattr(
        meta_channel,
        "binding_for_tenant",
        lambda tenant: {"tenant_id": tenant, "phone_number_id": "1234567890", "access_token": "tok"},
    )
    return state


def test_staff_reply_sends_through_adapter(monkeypatch):
    state = _prepare_send(monkeypatch, last_inbound_at=_iso(1))
    result = asyncio.run(
        inbox_wa.send_staff_reply(TENANT, "628111222333", "baik, kami cek", actor_id="owner-1", idempotency_key="k1")
    )
    assert result["ok"] is True and result["status"] == "sent"
    assert state["sent"] == [{"to": "628111222333", "text": "baik, kami cek", "key": "k1"}]
    assert state["recorded"][0]["sender"] == "staff"
    assert state["recorded"][0]["idempotency_key"] == "out:k1"


def test_staff_reply_outside_window_is_template_required(monkeypatch):
    # Adapter asli: jendela 24 jam tertutup → template_required tanpa Graph call.
    state = _prepare_send(monkeypatch, last_inbound_at=_iso(48), fake_adapter=False)
    result = asyncio.run(
        inbox_wa.send_staff_reply(TENANT, "628111222333", "halo", actor_id="owner-1", idempotency_key="k2")
    )
    assert result["ok"] is False and result["status"] == "template_required"
    assert state["sent"] == []  # tidak ada Graph call
    assert state["recorded"][0]["status"] == "template_required"


def test_staff_reply_blocked_for_opted_out_customer(monkeypatch):
    state = _prepare_send(monkeypatch, last_inbound_at=_iso(1), opted_out=True)
    result = asyncio.run(
        inbox_wa.send_staff_reply(TENANT, "628111", "halo", actor_id="owner-1", idempotency_key="k3")
    )
    assert result["status"] == "blocked" and result["reason"] == "opted_out"
    assert state["sent"] == []


def test_staff_reply_is_idempotent_for_same_key(monkeypatch):
    state = _prepare_send(
        monkeypatch,
        prior={"id": "msg-9", "status": "sent", "provider_message_id": "wamid.OUT"},
    )
    result = asyncio.run(
        inbox_wa.send_staff_reply(TENANT, "628111", "halo", actor_id="owner-1", idempotency_key="k4")
    )
    assert result["duplicate"] is True and result["message_id"] == "msg-9"
    assert result["ok"] is True
    assert state["sent"] == []  # tidak mengirim ulang


def test_staff_reply_requires_idempotency_key(monkeypatch):
    _prepare_send(monkeypatch, last_inbound_at=_iso(1))
    with pytest.raises(inbox_wa.InboxError):
        asyncio.run(inbox_wa.send_staff_reply(TENANT, "628111", "halo", actor_id="owner-1"))


def test_staff_reply_without_binding_fails_typed(monkeypatch):
    state = _prepare_send(monkeypatch, last_inbound_at=_iso(1))
    from src import meta_channel

    monkeypatch.setattr(meta_channel, "binding_for_tenant", lambda tenant: None)
    result = asyncio.run(
        inbox_wa.send_staff_reply(TENANT, "628111222333", "halo", actor_id="owner-1", idempotency_key="k5")
    )
    assert result["status"] == "failed" and result["reason"] == "channel_unavailable"
    assert state["sent"] == []


@pytest.mark.parametrize("prefix", ["EAA", "EAG", "EAZ"])
def test_staff_reply_failure_provider_error_is_sanitized_and_bounded(monkeypatch, prefix):
    from src.channels.base import ChannelSendResult
    from src.provider_errors import MAX_PROVIDER_ERROR_CHARS

    state = _prepare_send(monkeypatch, last_inbound_at=_iso(1))
    import src.channels.whatsapp_meta as wa

    token = prefix + "a" * 220
    detail = (
        "131000: Business Account locked\n"
        f"verify_token=plainSecret Bearer eyJ.secret {token} " + "x" * 300
    )

    async def failing_send(binding, to, text, *, last_inbound_at=None, idempotency_key=None):
        return ChannelSendResult.failed(detail)

    monkeypatch.setattr(wa, "send_text", failing_send)
    result = asyncio.run(
        inbox_wa.send_staff_reply(
            TENANT,
            "628111222333",
            "halo",
            actor_id="owner-1",
            idempotency_key="fail-1",
        )
    )
    assert result["status"] == "failed"
    error = state["recorded"][0]["provider_error"]
    assert error is not None
    assert len(error) <= MAX_PROVIDER_ERROR_CHARS
    assert error.startswith("131000: Business Account locked")
    assert token not in error
    assert "plainSecret" not in error
    assert "eyJ.secret" not in error
    assert result["reason"] is not None
    assert len(result["reason"]) <= MAX_PROVIDER_ERROR_CHARS
    assert token not in result["reason"]
    assert "plainSecret" not in result["reason"]


@pytest.mark.parametrize("prefix", ["EAA", "EAG", "EAZ"])
def test_record_outbound_sanitizes_provider_error_at_storage_boundary(monkeypatch, prefix):
    from src.provider_errors import MAX_PROVIDER_ERROR_CHARS, sanitize_provider_error

    captured: list[str] = []
    monkeypatch.setattr(
        inbox_wa, "_json", lambda sql, default: captured.append(sql) or {"id": "m1", "created_at": None}
    )
    token = prefix + "a" * 220
    raw = (
        "131000: Business Account locked\n"
        f"verify_token=plainSecret Bearer eyJ.secret {token} " + "x" * 300
    )
    expected = sanitize_provider_error(raw)
    assert expected is not None and len(expected) <= MAX_PROVIDER_ERROR_CHARS
    inbox_wa.record_outbound(
        TENANT,
        conversation="628111",
        text="halo",
        sender="staff",
        idempotency_key="out:k",
        status="failed",
        provider_error=raw,
    )
    sql = captured[0]
    assert expected.encode().hex() in sql
    assert token.encode().hex() not in sql
    assert "plainSecret".encode().hex() not in sql
    assert "eyJ.secret".encode().hex() not in sql


def test_record_outbound_keeps_normal_provider_error_text_intact(monkeypatch):
    captured: list[str] = []
    monkeypatch.setattr(
        inbox_wa, "_json", lambda sql, default: captured.append(sql) or {"id": "m1", "created_at": None}
    )
    message = "131000: Business Account locked"
    inbox_wa.record_outbound(
        TENANT,
        conversation="628111",
        text="halo",
        sender="staff",
        idempotency_key="out:normal",
        status="failed",
        provider_error=message,
    )
    assert message.encode().hex() in captured[0]


# ---------------------------------------------------------------------------
# Kompatibilitas legacy (fail-closed)
# ---------------------------------------------------------------------------


def test_legacy_sender_symbols_fail_closed():
    assert inbox_wa.sends_enabled() is False
    assert inbox_wa.staff_verified_conversation(None, TENANT, "628111") is None
    assert inbox_wa.queue_workflow_reply(TENANT, "628111", "halo", "k" * 64)["status"] == "skipped"
    assert inbox_wa.activation(TENANT) is None
    inbox_wa.tick(None, [])  # no-op, tidak melempar


def test_mode_follows_provider_approval(monkeypatch):
    monkeypatch.delenv("META_TECH_PROVIDER_APPROVED", raising=False)
    assert inbox_wa.mode() is None
    monkeypatch.setenv("META_TECH_PROVIDER_APPROVED", "1")
    assert inbox_wa.mode() == "official"


def test_schema_ddl_is_tenant_scoped_and_unique():
    ddl = inbox_wa.INBOX_SCHEMA_SQL
    assert "create table if not exists public.inbox_threads" in ddl
    assert "create table if not exists public.inbox_messages" in ddl
    assert "unique (tenant_id, channel, idempotency_key)" in ddl
    assert "enable row level security" in ddl
    assert "service_role" in ddl


def test_record_outbound_rejects_unknown_status(monkeypatch):
    with pytest.raises(inbox_wa.InboxError):
        inbox_wa.record_outbound(
            TENANT, conversation="628111", text="x", sender="staff", idempotency_key="k", status="aneh"
        )


def test_list_messages_is_tenant_scoped(monkeypatch):
    captured: list[str] = []

    def fake_json(sql, default):
        captured.append(sql)
        return []

    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    inbox_wa.list_messages(TENANT, "628111")
    assert f"'{TENANT}'" in captured[0]
    assert "conversation_id=" in captured[0]
