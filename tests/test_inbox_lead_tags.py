"""Sales Lite lead triage: classifier, Inbox store, REST routes and agent hook.

Everything is deterministic and offline: SQL is captured at the ``inbox_wa``
module boundary, and the routes run with their auth/readiness seams patched,
exactly like ``tests/test_inbox_routes.py``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src import inbox_wa, lead_triage, meta_runtime

# meta_runtime re-exports the inbound choke point; importing the parts module
# first would trip the documented facade import cycle.
runtime_inbox = meta_runtime

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"

INTRO_HOT = (
    "Hi! Goal: answer WhatsApp leads for our dental clinic. "
    "Messages per month: 1,200. We have a verified WhatsApp Business account "
    "and want to start this week."
)


def _request() -> SimpleNamespace:
    return SimpleNamespace(state=SimpleNamespace())


# ---------------------------------------------------------------------------
# Pure classifier
# ---------------------------------------------------------------------------


def test_prefilled_intro_with_volume_and_meta_readiness_is_hot():
    result = lead_triage.classify_lead_intent(INTRO_HOT)
    assert result["lead_tag"] == "hot"
    context = result["lead_context"]
    assert "answer WhatsApp leads" in context["goal"]
    assert context["message_volume"] == 1200
    assert context["message_period"] == "month"
    assert context["meta_ready"] is True
    assert {"goal", "message_volume", "meta_ready"} <= set(context["signals"])
    assert context["classifier"] == lead_triage.CLASSIFIER_VERSION


def test_a_smaller_engaged_inquiry_is_warm_not_hot():
    result = lead_triage.classify_lead_intent(
        "Hello, we handle about 150 chats per month and want to know more."
    )
    assert result["lead_tag"] == "warm"
    assert result["lead_context"]["message_volume"] == 150


def test_a_plain_decline_is_not_interested():
    result = lead_triage.classify_lead_intent("Thanks, not interested.")
    assert result["lead_tag"] == "not_interested"
    assert result["lead_context"]["signals"] == ["declined"]


@pytest.mark.parametrize("text", ["", "   ", "hi", "Halo, ada?", "p" * 4000])
def test_a_message_without_evidence_stays_unclassified(text):
    result = lead_triage.classify_lead_intent(text)
    assert result["lead_tag"] is None
    assert result["lead_context"] == {}


def test_missing_meta_app_is_recorded_as_not_ready():
    result = lead_triage.classify_lead_intent(
        "We don't have a Meta app yet but send 2,000 messages per month and need "
        "to automate replies asap."
    )
    assert result["lead_context"]["meta_ready"] is False
    assert result["lead_tag"] == "hot"


def test_caller_supplied_facts_fill_in_the_context():
    result = lead_triage.classify_lead_intent(
        "Interested, please set up a demo.",
        message_volume=800,
        site_scale=24,
        meta_ready=False,
    )
    context = result["lead_context"]
    assert context["message_volume"] == 800
    assert context["message_volume_source"] == "form"
    assert context["site_scale"] == 24
    assert context["meta_ready"] is False
    assert result["lead_tag"] == "hot"


@pytest.mark.parametrize(
    "value, expected",
    [("hot", "hot"), ("WARM", "warm"), ("not_interested", "not_interested"), ("qualified", "qualified"), ("", None), (None, None)],
)
def test_normalize_lead_tag_accepts_the_known_values(value, expected):
    assert lead_triage.normalize_lead_tag(value) == expected


@pytest.mark.parametrize("value", ["burning", "HOT LEAD", 7, ["hot"]])
def test_normalize_lead_tag_rejects_unknown_values(value):
    with pytest.raises(ValueError):
        lead_triage.normalize_lead_tag(value)


# ---------------------------------------------------------------------------
# Inbox store
# ---------------------------------------------------------------------------


def _capture_json(monkeypatch, payload):
    captured: list[str] = []

    def fake_json(sql, default):
        captured.append(sql)
        return payload

    monkeypatch.setattr(inbox_wa, "_json", fake_json)
    return captured


def test_set_lead_tag_is_tenant_scoped_and_merges_context(monkeypatch):
    row = {
        "conversation_id": "628111222333",
        "channel": "whatsapp",
        "lead_tag": "hot",
        "lead_context": {"goal": "book visits"},
    }
    captured = _capture_json(monkeypatch, row)
    result = inbox_wa.set_lead_tag(
        TENANT,
        "628111222333",
        "hot",
        context={"goal": "book visits"},
        channel="whatsapp",
    )
    assert result == row
    sql = captured[0]
    assert f"'{TENANT}'" in sql
    assert "t.channel=" in sql and "conversation_id=" in sql
    assert "lead_tag=" in sql
    assert "lead_context=coalesce(t.lead_context" in sql
    assert "goal".encode().hex() in sql
    assert "AND t.lead_tag IS NULL" not in sql


def test_set_lead_tag_can_clear_the_tag_and_the_context(monkeypatch):
    captured = _capture_json(monkeypatch, {"conversation_id": "628111", "lead_tag": None})
    inbox_wa.set_lead_tag(TENANT, "628111", None, channel="whatsapp")
    assert "lead_tag=NULL" in captured[0]
    assert "lead_context='{}'::jsonb" in captured[0]


def test_only_if_unset_guards_the_update_and_reports_nothing_written(monkeypatch):
    captured = _capture_json(monkeypatch, None)
    result = inbox_wa.set_lead_tag(
        TENANT, "628111", "warm", context={"goal": "x"}, channel="whatsapp", only_if_unset=True
    )
    assert result is None
    assert "AND t.lead_tag IS NULL" in captured[0]


def test_set_lead_tag_rejects_an_unknown_tag(monkeypatch):
    _capture_json(monkeypatch, None)
    with pytest.raises(inbox_wa.InboxError):
        inbox_wa.set_lead_tag(TENANT, "628111", "burning", channel="whatsapp")


def test_list_threads_filters_by_lead_tag(monkeypatch):
    captured = _capture_json(monkeypatch, {"items": [], "complete": True})
    inbox_wa.list_threads(TENANT, lead_tag="hot")
    sql = captured[0]
    assert "lead_tag" in sql
    assert inbox_wa.literal("hot") in sql

    unfiltered = _capture_json(monkeypatch, {"items": [], "complete": True})
    inbox_wa.list_threads(TENANT)
    assert "AND t.lead_tag=" not in unfiltered[-1]


def test_first_inbound_text_reads_the_earliest_customer_message(monkeypatch):
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        return "  Goal: answer leads  "

    monkeypatch.setattr(inbox_wa, "_query", fake_query)
    assert inbox_wa.first_inbound_text(TENANT, "628111", channel="webchat") == "Goal: answer leads"
    sql = captured[0]
    assert f"'{TENANT}'" in sql
    assert "direction='inbound'" in sql
    assert "ORDER BY created_at ASC" in sql


# ---------------------------------------------------------------------------
# Inbox REST routes
# ---------------------------------------------------------------------------


@pytest.fixture()
def patched(monkeypatch):
    import src.unified_server_inbox_routes as routes
    import src.routes.inbox.leads as leads

    monkeypatch.setattr(routes, "_tenant_scope", lambda request: TENANT)
    monkeypatch.setattr(routes, "_owner", lambda request: "owner-1")
    monkeypatch.setattr(routes, "_inbox_ready", lambda tenant, channel=None: None)
    monkeypatch.setattr(
        leads, "_resolve_thread", lambda tenant, conversation, channel: ("whatsapp", {"generation": 1})
    )
    monkeypatch.setattr(inbox_wa, "staff_directory", lambda tenant: {})
    monkeypatch.setattr(inbox_wa, "channel_statuses", lambda tenant: [])
    return routes


def test_inbox_list_passes_the_lead_tag_filter(monkeypatch, patched):
    seen: dict = {}

    def fake_list(tenant, *, limit=100, channel=None, lead_tag=None):
        seen.update({"tenant": tenant, "limit": limit, "channel": channel, "lead_tag": lead_tag})
        return {
            "items": [
                {
                    "conversation_id": "628111222333",
                    "channel": "whatsapp",
                    "mode": "ai",
                    "state": "ai_handling",
                    "generation": 2,
                    "lead_tag": "hot",
                    "lead_context": {"goal": "book visits"},
                }
            ],
            "complete": True,
        }

    monkeypatch.setattr(inbox_wa, "list_threads", fake_list)
    result = patched.inbox_list(_request(), channel=None, lead_tag="hot", limit=25)
    assert seen == {"tenant": TENANT, "limit": 25, "channel": None, "lead_tag": "hot"}
    assert result["lead_tag"] == "hot"
    item = result["items"][0]
    assert item["lead_tag"] == "hot"
    assert item["lead_context"] == {"goal": "book visits"}
    assert item["state"] == "ai_handling"


def test_inbox_list_rejects_an_unknown_tag(patched):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        patched.inbox_list(_request(), channel=None, lead_tag="burning", limit=100)
    assert exc.value.status_code == 422


def test_inbox_list_requires_a_real_channel(patched):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        patched.inbox_list(_request(), channel="telegram", lead_tag=None, limit=100)
    assert exc.value.status_code == 422


def test_change_lead_tag_persists_and_audits(monkeypatch, patched):
    from src.routes.inbox.leads import LeadTagChange

    seen: dict = {}

    def fake_set(tenant, conversation, tag, *, context=None, channel=None, actor_id=None):
        seen.update(
            {
                "tenant": tenant,
                "conversation": conversation,
                "tag": tag,
                "context": context,
                "channel": channel,
                "actor": actor_id,
            }
        )
        return {
            "conversation_id": conversation,
            "channel": channel,
            "lead_tag": tag,
            "lead_context": context or {},
        }

    monkeypatch.setattr(inbox_wa, "set_lead_tag", fake_set)
    request = _request()
    result = patched.change_lead_tag(
        request,
        "628111222333",
        LeadTagChange(lead_tag="hot", lead_context={"goal": "book visits"}),
    )
    assert seen == {
        "tenant": TENANT,
        "conversation": "628111222333",
        "tag": "hot",
        "context": {"goal": "book visits"},
        "channel": "whatsapp",
        "actor": "owner-1",
    }
    assert result["lead_tag"] == "hot"
    assert request.state.audit_detail["lead_tag"] == "hot"


def test_change_lead_tag_rejects_an_unknown_tag(monkeypatch, patched):
    from fastapi import HTTPException
    from src.routes.inbox.leads import LeadTagChange

    with pytest.raises(HTTPException) as exc:
        patched.change_lead_tag(_request(), "628111", LeadTagChange(lead_tag="burning"))
    assert exc.value.status_code == 422


def test_change_lead_tag_reports_a_missing_conversation(monkeypatch, patched):
    from fastapi import HTTPException
    from src.routes.inbox.leads import LeadTagChange

    def missing(*args, **kwargs):
        raise inbox_wa.InboxError("thread not found")

    monkeypatch.setattr(inbox_wa, "set_lead_tag", missing)
    with pytest.raises(HTTPException) as exc:
        patched.change_lead_tag(_request(), "628111", LeadTagChange(lead_tag="warm"))
    assert exc.value.status_code == 404


def test_triage_route_tags_a_prefilled_intro(monkeypatch, patched):
    def fake_first(tenant, conversation, *, channel="whatsapp"):
        return INTRO_HOT

    def fake_thread(tenant, conversation, *, channel="whatsapp"):
        return {"conversation_id": conversation, "channel": channel, "lead_tag": None}

    seen: dict = {}

    def fake_set(tenant, conversation, tag, *, context=None, channel=None, actor_id=None, only_if_unset=False):
        seen.update({"tag": tag, "context": context, "only_if_unset": only_if_unset})
        return {
            "conversation_id": conversation,
            "channel": channel,
            "lead_tag": tag,
            "lead_context": context or {},
        }

    monkeypatch.setattr(inbox_wa, "first_inbound_text", fake_first)
    monkeypatch.setattr(inbox_wa, "thread", fake_thread)
    monkeypatch.setattr(inbox_wa, "set_lead_tag", fake_set)
    request = _request()
    result = patched.triage_lead(request, "628111222333", None)
    assert result["applied"] is True
    assert result["lead_tag"] == "hot"
    assert result["conversation_id"] == "628111222333"
    assert seen["tag"] == "hot"
    assert seen["context"]["message_volume"] == 1200
    assert request.state.audit_detail["lead_tag"] == "hot"


def test_triage_route_keeps_an_existing_human_decision(monkeypatch, patched):
    def fake_thread(tenant, conversation, *, channel="whatsapp"):
        return {"conversation_id": conversation, "channel": channel, "lead_tag": "qualified"}

    def forbidden(*args, **kwargs):
        raise AssertionError("an existing tag must not be overwritten")

    monkeypatch.setattr(inbox_wa, "first_inbound_text", lambda *a, **k: INTRO_HOT)
    monkeypatch.setattr(inbox_wa, "thread", fake_thread)
    monkeypatch.setattr(inbox_wa, "set_lead_tag", forbidden)
    result = patched.triage_lead(_request(), "628111222333", None)
    assert result["applied"] is False
    assert result["lead_tag"] == "qualified"


def test_triage_route_applies_nothing_without_evidence(monkeypatch, patched):
    def fake_thread(tenant, conversation, *, channel="whatsapp"):
        return {"conversation_id": conversation, "channel": channel, "lead_tag": None}

    def forbidden(*args, **kwargs):
        raise AssertionError("a plain greeting must not be tagged")

    monkeypatch.setattr(inbox_wa, "first_inbound_text", lambda *a, **k: "hi")
    monkeypatch.setattr(inbox_wa, "thread", fake_thread)
    monkeypatch.setattr(inbox_wa, "set_lead_tag", forbidden)
    result = patched.triage_lead(_request(), "628111222333", None)
    assert result["applied"] is False
    assert result["lead_tag"] is None


# ---------------------------------------------------------------------------
# Agent-callable hook + the automatic inbound path
# ---------------------------------------------------------------------------


def test_agent_set_lead_tag_hook_delegates_to_the_store(monkeypatch):
    seen: dict = {}

    def fake_set(tenant, conversation, tag, *, context=None, channel=None, actor_id=None):
        seen.update({"tenant": tenant, "tag": tag, "context": context})
        return {"conversation_id": conversation, "lead_tag": tag}

    monkeypatch.setattr(inbox_wa, "set_lead_tag", fake_set)
    row = lead_triage.set_lead_tag(TENANT, "628111", "qualified", context={"source": "human"})
    assert row["lead_tag"] == "qualified"
    assert seen == {"tenant": TENANT, "tag": "qualified", "context": {"source": "human"}}


def _event(text: str):
    from src.contracts.d24 import ChannelInboundEvent

    return ChannelInboundEvent(
        channel="whatsapp",
        tenant_id=TENANT,
        event_id="wamid.hub01",
        kind="message",
        sender="628111222333",
        recipient="1234567890",
        occurred_at=datetime.now(timezone.utc),
        text=text,
    )


def test_store_inbound_auto_tags_a_prefilled_intro(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "record_inbound",
        lambda tenant, **kwargs: inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        ),
    )
    seen: dict = {}

    def fake_set(tenant, conversation, tag, **kwargs):
        seen.update({"tenant": tenant, "conversation": conversation, "tag": tag, **kwargs})
        return {"lead_tag": tag}

    monkeypatch.setattr(inbox_wa, "set_lead_tag", fake_set)
    record = runtime_inbox._store_inbound(_event(INTRO_HOT))
    assert record.stored is True
    assert seen["tenant"] == TENANT
    assert seen["conversation"] == "628111222333"
    assert seen["tag"] == "hot"
    assert seen["only_if_unset"] is True
    assert seen["context"]["message_volume"] == 1200


def test_store_inbound_does_not_tag_a_plain_greeting(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "record_inbound",
        lambda tenant, **kwargs: inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        ),
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("plain greetings must not reach the lead store")

    monkeypatch.setattr(inbox_wa, "set_lead_tag", forbidden)
    assert runtime_inbox._store_inbound(_event("Hi there")).stored is True


def test_a_broken_lead_store_never_loses_the_stored_message(monkeypatch):
    monkeypatch.setattr(
        inbox_wa,
        "record_inbound",
        lambda tenant, **kwargs: inbox_wa.InboundRecord(
            stored=True, duplicate=False, motif="stored", mode="ai", generation=0, opted_out=False
        ),
    )

    def boom(*args, **kwargs):
        raise inbox_wa.InboxStoreUnavailable("store down")

    monkeypatch.setattr(inbox_wa, "set_lead_tag", boom)
    record = runtime_inbox._store_inbound(_event(INTRO_HOT))
    assert record.stored is True
