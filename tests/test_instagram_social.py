"""Instagram DM (Page-linked) shared Meta-social helpers: HMAC, identity, window,
Graph verify/send and encrypted binding storage."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from src import meta_channel, meta_runtime, meta_social_channel
from src.channels import instagram, meta_social
from src.channels.meta_social import (
    MAX_TEXT_CHARS,
    conversation_id,
    normalize_identity,
    parse_webhook,
    service_window_open,
    verify_meta_signature,
)
from src.meta_social_setup import verify_social_setup
from src.provider_errors import MAX_PROVIDER_ERROR_CHARS

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
PAGE = "123456789012345"
IG = "17841400000000000"
OTHER_IG = "17841400000000001"
IGSID = "987654321098765"
TOKEN = "EAG" + "a" * 150
SECRET = "0123456789abcdef0123456789abcdef"
VERIFY = "vn-verify-0123456789abcdef"
PER_TENANT_VERIFY = "AbCdEfGhIjKlMnOpQrStUvWxYz012345"
APP_ID = "30013707161549132"

PAGES_READ_ENGAGEMENT_ERROR = (
    "(#100) Object does not exist, cannot be loaded due to missing permission or reviewable "
    "feature, or does not support this operation. This endpoint requires the "
    "'pages_read_engagement' permission or the 'Page Public Content Access' feature or the "
    "'Page Public Metadata Access' feature."
)
PAGE_TOKEN_PERMISSIONS_ERROR = "(#100) Tried accessing nonexisting field (permissions)"
WHATSAPP_COPY_MARKERS = (
    "waba",
    "phone number id",
    "whatsapp manager",
    "whatsapp",
    "system user",
    "system-user",
)


def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _payload(
    *messaging: dict,
    ig: str = IG,
    timestamp: int = 1_700_000_000_000,
) -> dict:
    return {
        "object": "instagram",
        "entry": [
            {
                "id": ig,
                "time": timestamp,
                "messaging": list(messaging),
            }
        ],
    }


def _message(
    mid: str | None = "m_1",
    text: str = "halo",
    *,
    sender: str = IGSID,
    recipient: str = IG,
    timestamp: int = 1_700_000_000_000,
) -> dict:
    message: dict = {"text": text}
    if mid is not None:
        message["mid"] = mid
    return {
        "sender": {"id": sender},
        "recipient": {"id": recipient},
        "timestamp": timestamp,
        "message": message,
    }


@pytest.fixture()
def meta_env(monkeypatch):
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", VERIFY)
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("META_GRAPH_BASE_URL", "https://graph.facebook.com")
    monkeypatch.setenv("META_GRAPH_VERSION", "v21.0")


# ---------------------------------------------------------------------------
# Signature verification
# ---------------------------------------------------------------------------


def test_hmac_signature_accepts_exact_raw_body(meta_env):
    body = json.dumps(_payload(_message())).encode()
    assert verify_meta_signature({"X-Hub-Signature-256": _sign(SECRET, body)}, body) is True
    assert instagram.verify_webhook({"x-hub-signature-256": _sign(SECRET, body)}, body) is True


def test_hmac_signature_rejects_tampered_missing_and_malformed(meta_env):
    body = json.dumps(_payload(_message())).encode()
    signature = _sign(SECRET, body)
    assert verify_meta_signature({"X-Hub-Signature-256": signature}, body + b" ") is False
    assert verify_meta_signature({"X-Hub-Signature-256": "sha256=" + "0" * 64}, body) is False
    assert verify_meta_signature({"X-Hub-Signature-256": "deadbeef"}, body) is False
    assert verify_meta_signature({}, body) is False
    assert verify_meta_signature({"X-Hub-Signature-256": signature}, "not-bytes") is False  # type: ignore[arg-type]


def test_hmac_signature_fails_closed_without_secret(monkeypatch):
    monkeypatch.delenv("META_APP_SECRET", raising=False)
    body = b"{}"
    assert verify_meta_signature({"X-Hub-Signature-256": _sign(SECRET, body)}, body) is False


# ---------------------------------------------------------------------------
# Identity normalization and parse
# ---------------------------------------------------------------------------


def test_identity_normalization_is_asset_scoped():
    identity = normalize_identity("instagram", IG, IGSID)
    assert identity is not None
    assert identity.as_dict() == {
        "channel": "instagram",
        "asset_id": IG,
        "peer_id": IGSID,
    }
    assert conversation_id("instagram", IG, IGSID) == f"instagram:{IG}:{IGSID}"
    assert conversation_id("instagram", OTHER_IG, IGSID) != conversation_id("instagram", IG, IGSID)
    assert normalize_identity("instagram", "not-digits", IGSID) is None
    assert normalize_identity("whatsapp", IG, IGSID) is None


def test_parse_text_normalizes_instagram_asset_and_igsid(meta_env):
    parsed = parse_webhook(
        _payload(_message(text="  hello team  ")),
        channel="instagram",
        tenant_id=TENANT,
    )
    assert parsed.unsupported == ()
    assert len(parsed.events) == 1
    event = parsed.events[0]
    assert event.channel == "instagram"
    assert event.kind == "message"
    assert event.event_id == f"{IG}:m_1"
    assert event.raw["mid"] == "m_1"
    assert event.raw["provider_message_id"] == "m_1"
    assert event.sender == IGSID
    assert event.recipient == IG
    assert event.text == "hello team"
    assert event.raw["identity"] == {
        "channel": "instagram",
        "asset_id": IG,
        "peer_id": IGSID,
    }
    assert meta_runtime.conversation_for_event(event) == f"instagram:{IG}:{IGSID}"
    assert parsed.provider == {"channel": "instagram", "object": "instagram"}


def test_parse_rejects_wrong_object_and_reports_non_text_without_crashing(meta_env):
    page_payload = {"object": "page", "entry": []}
    parsed = parse_webhook(page_payload, channel="instagram", tenant_id=TENANT)
    assert parsed.events == ()
    assert parsed.unsupported == ("object:page",)

    long_text = "x" * (MAX_TEXT_CHARS + 300)
    parsed = parse_webhook(_payload(_message(text=long_text)), channel="instagram", tenant_id=TENANT)
    assert len(parsed.events[0].text or "") == MAX_TEXT_CHARS

    attachment = _message(text="")
    attachment["message"]["attachments"] = [{"type": "image", "payload": {"url": "https://example.test/x"}}]
    parsed = parse_webhook(_payload(attachment), channel="instagram", tenant_id=TENANT)
    assert parsed.events == ()
    assert "message:attachment_not_supported" in parsed.unsupported

    missing_mid = parse_webhook(_payload(_message(mid=None)), channel="instagram", tenant_id=TENANT)
    assert missing_mid.events == ()
    assert "message:missing_mid" in missing_mid.unsupported


def test_parse_dedupes_same_mid_per_asset_without_cross_asset_collision(meta_env):
    payload = {
        "object": "instagram",
        "entry": [
            {"id": IG, "time": 1_700_000_000_000, "messaging": [_message("m_same", "ig one")]},
            {
                "id": OTHER_IG,
                "time": 1_700_000_000_000,
                "messaging": [_message("m_same", "ig two", recipient=OTHER_IG)],
            },
        ],
    }
    parsed = parse_webhook(payload, channel="instagram", tenant_id=TENANT)
    assert len(parsed.events) == 2
    assert [event.event_id for event in parsed.events] == [
        f"{IG}:m_same",
        f"{OTHER_IG}:m_same",
    ]
    assert all(event.raw["mid"] == "m_same" for event in parsed.events)
    assert meta_runtime.conversation_for_event(parsed.events[0]) != meta_runtime.conversation_for_event(
        parsed.events[1]
    )


def test_parse_dedupes_repeated_mids_in_one_batch(meta_env):
    parsed = parse_webhook(
        _payload(_message("m_dup", "first"), _message("m_dup", "retry"), _message("m_2", "second")),
        channel="instagram",
        tenant_id=TENANT,
    )
    assert [event.event_id for event in parsed.events] == [f"{IG}:m_dup", f"{IG}:m_2"]


# ---------------------------------------------------------------------------
# Staff echo suppression
# ---------------------------------------------------------------------------


def test_parse_staff_echoes_are_not_message_events(meta_env):
    echo = _message("m_echo", "account reply", sender=IG, recipient=IGSID)
    echo["message"]["is_echo"] = True
    account_sent = _message("m_acct", "account sent without flag", sender=IG, recipient=IGSID)
    parsed = parse_webhook(
        _payload(echo, account_sent, _message("m_in", "customer")),
        channel="instagram",
        tenant_id=TENANT,
    )
    messages = [event for event in parsed.events if event.kind == "message"]
    echoes = [event for event in parsed.events if event.kind == "unknown"]
    assert [event.event_id for event in messages] == [f"{IG}:m_in"]
    assert len(echoes) == 2
    assert all(event.text == "echo" and event.raw["echo"] is True for event in echoes)
    assert {event.raw["staff_echo"] for event in echoes} == {True}
    assert all(event.raw["identity"]["asset_id"] == IG for event in echoes)
    assert all(event.raw["identity"]["peer_id"] == IGSID for event in echoes)


def test_non_message_webhook_items_are_reported_and_ignored(meta_env):
    postback = {
        "sender": {"id": IGSID},
        "recipient": {"id": IG},
        "timestamp": 1_700_000_000_000,
        "postback": {"title": "Start", "payload": "START"},
    }
    parsed = parse_webhook(_payload(postback), channel="instagram", tenant_id=TENANT)
    assert parsed.events == ()
    assert parsed.unsupported == ("messaging:postback",)


# ---------------------------------------------------------------------------
# 24-hour window and outbound
# ---------------------------------------------------------------------------


def _binding(**overrides) -> dict:
    binding = {
        "tenant_id": TENANT,
        "channel": "instagram",
        "page_id": PAGE,
        "ig_id": IG,
        "instagram_user_id": IG,
        "external_id": IG,
        "asset_id": IG,
        "access_token": TOKEN,
        "verify_token": PER_TENANT_VERIFY,
    }
    binding.update(overrides)
    return binding


def _recent(hours: float = 1.0) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def test_send_text_inside_window_posts_to_instagram_asset_not_page(meta_env, monkeypatch):
    calls: list[dict] = []

    def fake_post(url, token, payload, *, timeout=7.0):
        calls.append({"url": url, "token": token, "payload": dict(payload)})
        return 200, {"recipient_id": IGSID, "message_id": "m_out_ig_1"}

    monkeypatch.setattr(meta_social, "_post_json", fake_post)
    result = asyncio.run(
        instagram.send_text(
            _binding(),
            f"instagram:{IG}:{IGSID}",
            "Hi from the team",
            last_inbound_at=_recent(),
            idempotency_key="evt-ig-1",
        )
    )
    assert result.ok and result.provider_message_id == "m_out_ig_1"
    assert calls[0]["url"] == f"https://graph.facebook.com/v21.0/{IG}/messages"
    assert PAGE not in calls[0]["url"]
    assert calls[0]["token"] == TOKEN
    assert calls[0]["payload"]["recipient"] == {"id": IGSID}
    assert calls[0]["payload"]["messaging_type"] == "RESPONSE"
    assert calls[0]["payload"]["message"]["text"] == "Hi from the team"


@pytest.mark.parametrize("last_inbound", [_recent(25), None])
def test_send_text_outside_window_is_typed_refusal_without_network(
    meta_env, monkeypatch, last_inbound
):
    def explode(*args, **kwargs):  # pragma: no cover - must never be called
        raise AssertionError("Graph must not be called outside the 24-hour window")

    monkeypatch.setattr(meta_social, "_post_json", explode)
    result = asyncio.run(
        instagram.send_text(
            _binding(),
            f"instagram:{IG}:{IGSID}",
            "too late",
            last_inbound_at=last_inbound,
        )
    )
    assert result.ok is False
    assert result.status == "template_required"
    assert result.error_code == "window_closed"
    assert "Instagram DM 24-hour" in result.detail


@pytest.mark.parametrize("channel", ["messenger", "instagram"])
@pytest.mark.parametrize("subcode", ["2018278", 2018278])
def test_subcode_only_window_error_maps_for_both_channels(meta_env, monkeypatch, channel, subcode):
    """Regression guard: Graph may return error_subcode as a numeric string."""
    asset = PAGE if channel == "messenger" else IG
    peer = IGSID
    binding = (
        _binding()
        if channel == "instagram"
        else {
            "tenant_id": TENANT,
            "channel": "messenger",
            "page_id": PAGE,
            "external_id": PAGE,
            "access_token": TOKEN,
            "verify_token": PER_TENANT_VERIFY,
        }
    )
    monkeypatch.setattr(
        meta_social,
        "_post_json",
        lambda *a, **k: (
            400,
            {
                "error": {
                    "code": 10,
                    "error_subcode": subcode,
                    "message": f"Bare rejection {TOKEN} {SECRET} {PER_TENANT_VERIFY}",
                }
            },
        ),
    )
    result = asyncio.run(
        meta_social.send_text(
            channel,
            binding,
            f"{channel}:{asset}:{peer}",
            "outside",
            last_inbound_at=_recent(),
        )
    )
    assert result.ok is False
    assert result.status == "template_required"
    assert result.error_code == "window_closed"
    assert len(result.detail) <= MAX_PROVIDER_ERROR_CHARS
    for secret in (TOKEN, SECRET, PER_TENANT_VERIFY):
        assert secret not in result.detail
        assert secret not in repr(result)


def test_send_text_error_sanitizes_token_secret_and_verify_token(meta_env, monkeypatch):
    monkeypatch.setattr(
        meta_social,
        "_post_json",
        lambda *a, **k: (
            400,
            {
                "error": {
                    "code": 190,
                    "message": (
                        f"Invalid token {TOKEN} app_secret={SECRET} "
                        f"verify_token={PER_TENANT_VERIFY} bare {SECRET} {PER_TENANT_VERIFY}"
                    ),
                }
            },
        ),
    )
    result = asyncio.run(
        instagram.send_text(
            _binding(),
            f"instagram:{IG}:{IGSID}",
            "hello",
            last_inbound_at=_recent(),
        )
    )
    assert result.ok is False and result.status == "failed"
    assert result.error_code == "190"
    assert len(result.detail) <= MAX_PROVIDER_ERROR_CHARS
    for secret in (TOKEN, SECRET, PER_TENANT_VERIFY):
        assert secret not in result.detail
        assert secret not in repr(result)
    assert "[redacted]" in result.detail


def test_send_text_error_redacts_bare_per_tenant_verify_token_without_env(
    meta_env, monkeypatch
):
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)
    monkeypatch.setattr(
        meta_social,
        "_post_json",
        lambda *a, **k: (
            400,
            {
                "error": {
                    "code": 100,
                    "message": (
                        f"Invalid parameter token {TOKEN} secret {SECRET} "
                        f"and bare tenant token {PER_TENANT_VERIFY}"
                    ),
                }
            },
        ),
    )
    result = asyncio.run(
        instagram.send_text(
            _binding(),
            f"instagram:{IG}:{IGSID}",
            "hello",
            last_inbound_at=_recent(),
        )
    )
    assert result.ok is False and result.status == "failed"
    assert len(result.detail) <= MAX_PROVIDER_ERROR_CHARS
    for secret in (TOKEN, SECRET, PER_TENANT_VERIFY):
        assert secret not in result.detail
        assert secret not in repr(result)


def test_send_text_error_resolves_stored_per_tenant_verify_token_when_binding_omits_it(
    meta_env, monkeypatch
):
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)
    binding = _binding()
    binding.pop("verify_token")
    monkeypatch.setattr(
        meta_social_channel,
        "stored_verify_token",
        lambda tenant, channel="messenger": PER_TENANT_VERIFY,
    )
    monkeypatch.setattr(
        meta_social,
        "_post_json",
        lambda *a, **k: (
            400,
            {
                "error": {
                    "code": 100,
                    "message": f"rejected bare {PER_TENANT_VERIFY} and {TOKEN}",
                }
            },
        ),
    )
    result = asyncio.run(
        instagram.send_text(
            binding,
            f"instagram:{IG}:{IGSID}",
            "hello",
            last_inbound_at=_recent(),
        )
    )
    assert PER_TENANT_VERIFY not in result.detail
    assert TOKEN not in result.detail


def test_send_text_rejects_other_asset_and_bad_recipient(meta_env):
    result = asyncio.run(
        instagram.send_text(
            _binding(),
            f"instagram:{OTHER_IG}:{IGSID}",
            "hello",
            last_inbound_at=_recent(),
        )
    )
    assert result.error_code == "channel_changed"
    invalid = asyncio.run(
        instagram.send_text(_binding(), "bad:recipient:value", "hello", last_inbound_at=_recent())
    )
    assert invalid.error_code == "invalid_recipient"


# ---------------------------------------------------------------------------
# Graph verification (mocked transport, no real Meta calls)
# ---------------------------------------------------------------------------


def _verify_handler(
    *,
    page_id: str = PAGE,
    page_node_id: str = PAGE,
    linked: dict | None | bool = True,
    me_id: str = PAGE,
    permissions: list[dict] | None = None,
    subscribed_fields: list[str] | None = None,
    post_error: dict | None = None,
):
    seen: list[httpx.Request] = []
    perms = permissions if permissions is not None else [
        {"permission": "instagram_basic", "status": "granted"},
        {"permission": "instagram_manage_messages", "status": "granted"},
        {"permission": "pages_show_list", "status": "granted"},
        {"permission": "pages_manage_metadata", "status": "granted"},
    ]
    fields = (
        subscribed_fields
        if subscribed_fields is not None
        else ["messages", "messaging_postbacks"]
    )
    linked_account = (
        {"id": IG, "username": "voicenow_test"} if linked is True else linked
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert TOKEN not in str(request.url), "access token must never be in a URL"
        assert request.headers.get("Authorization") == f"Bearer {TOKEN}"
        path = request.url.path
        if request.method == "GET" and path.endswith(f"/{PAGE}"):
            body = {"id": page_node_id, "name": "VoiceNow Test Page"}
            if linked is not False:
                body["instagram_business_account"] = linked_account
            return httpx.Response(200, json=body)
        if request.method == "GET" and path.endswith("/me"):
            return httpx.Response(200, json={"id": me_id, "name": "VoiceNow"})
        if request.method == "GET" and path.endswith("/me/permissions"):
            return httpx.Response(200, json={"data": perms})
        if path.endswith(f"/{PAGE}/subscribed_apps"):
            if request.method == "POST":
                if post_error is not None:
                    return httpx.Response(400, json={"error": post_error})
                return httpx.Response(200, json={"success": True})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "999",
                            "name": "VoiceNow Test App",
                            "subscribed_fields": fields,
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"error": {"code": 100, "message": "unexpected path"}})

    return httpx.MockTransport(handler), seen


def test_verify_instagram_setup_passes_with_all_checks(meta_env):
    transport, seen = _verify_handler()
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        transport=transport,
        version="v21.0",
        base_url="https://graph.facebook.com",
    )
    assert report["ok"] is True
    assert report["channel"] == "instagram"
    assert report["asset_id"] == IG
    assert report["page_id"] == PAGE
    assert report["required_permissions"] == [
        "instagram_basic",
        "instagram_manage_messages",
        "pages_show_list",
        "pages_manage_metadata",
    ]
    assert report["required_subscribed_fields"] == ["messages", "messaging_postbacks"]
    assert report["asset"]["ok"] is True
    assert report["asset"]["name"] == "voicenow_test"
    assert report["asset"]["username"] == "voicenow_test"
    assert report["asset"]["linked_ig_id"] == IG
    assert report["permissions"]["ok"] is True
    assert report["permissions"]["missing"] == []
    assert report["subscription"]["ok"] is True
    assert report["subscription"]["subscribed_fields"] == ["messages", "messaging_postbacks"]
    assert report["subscription"]["required_fields"] == ["messages", "messaging_postbacks"]
    assert TOKEN not in json.dumps(report)
    assert SECRET not in json.dumps(report)
    page_get = [
        req
        for req in seen
        if req.method == "GET" and req.url.path.endswith(f"/{PAGE}")
    ]
    assert page_get and "instagram_business_account{id,username}" in page_get[0].url.params["fields"]
    posts = [req for req in seen if req.method == "POST"]
    assert [req.url.path for req in posts] == [f"/v21.0/{PAGE}/subscribed_apps"]
    assert posts[0].url.params["subscribed_fields"] == "messages,messaging_postbacks"
    assert not any(f"/{IG}/subscribed_apps" in req.url.path for req in seen)


def test_verify_instagram_rejects_mismatched_linked_account(meta_env):
    transport, seen = _verify_handler(
        linked={"id": OTHER_IG, "username": "other_account"}
    )
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        transport=transport,
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["asset"]["ok"] is False
    assert report["asset"]["state"] == "attention"
    assert report["asset"]["error"]["kind"] == "instagram_mismatch"
    assert OTHER_IG in report["asset"]["detail"]
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.method == "POST" for req in seen)
    assert TOKEN not in json.dumps(report)


def test_verify_instagram_rejects_page_without_professional_account(meta_env):
    transport, seen = _verify_handler(linked=False)
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        transport=transport,
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["asset"]["ok"] is False
    assert report["asset"]["error"]["kind"] == "instagram_not_linked"
    assert "Professional" in report["asset"]["detail"]
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.method == "POST" for req in seen)


def test_verify_instagram_rejects_token_for_another_asset(meta_env):
    transport, seen = _verify_handler(me_id="555555555555")
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        transport=transport,
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["asset"]["state"] == "attention"
    assert report["asset"]["error"]["kind"] == "wrong_asset"
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.url.path.endswith("/subscribed_apps") for req in seen)


def test_verify_instagram_reports_missing_permission_honestly(meta_env):
    transport, _ = _verify_handler(
        permissions=[
            {"permission": "instagram_basic", "status": "granted"},
            {"permission": "pages_show_list", "status": "granted"},
            {"permission": "pages_manage_metadata", "status": "granted"},
        ]
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["permissions"]["state"] == "attention"
    assert report["permissions"]["missing"] == ["instagram_manage_messages"]


def test_verify_instagram_reports_missing_messages_subscription(meta_env):
    transport, _ = _verify_handler(subscribed_fields=["messaging_postbacks"])
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["subscription"]["state"] == "attention"
    assert report["subscription"]["error"]["kind"] == "subscription_missing_fields"
    assert report["subscription"]["required_fields"] == ["messages", "messaging_postbacks"]


def test_verify_instagram_sanitizes_graph_errors_bare_and_labeled(meta_env, monkeypatch):
    monkeypatch.delenv("META_WEBHOOK_VERIFY_TOKEN", raising=False)
    leaky = {
        "code": 190,
        "message": (
            f"Cannot parse access token {TOKEN} app_secret={SECRET} "
            f"verify_token={PER_TENANT_VERIFY} bare {SECRET} {PER_TENANT_VERIFY}"
        ),
    }
    transport, _ = _verify_handler(post_error=leaky)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(400, json={"error": leaky})
        return transport.handle_request(request)

    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        verify_token=PER_TENANT_VERIFY,
        transport=httpx.MockTransport(handler),
        version="v21.0",
    )
    payload = json.dumps(report)
    assert report["ok"] is False
    assert report["subscription"]["state"] == "failed"
    for secret in (TOKEN, SECRET, PER_TENANT_VERIFY):
        assert secret not in payload
    assert len(report["subscription"]["detail"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["subscription"]["error"]["message"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["subscription"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS


def test_verify_instagram_requires_valid_page_id(meta_env):
    with pytest.raises(ValueError):
        verify_social_setup("instagram", IG, TOKEN, page_id=None)
    with pytest.raises(ValueError):
        verify_social_setup("instagram", IG, TOKEN, page_id="not-digits")
    with pytest.raises(ValueError):
        verify_social_setup("instagram", "bad-ig", TOKEN, page_id=PAGE)


def _ig_fallback_debug_data(
    *,
    page_targets: list[str] | None = None,
    ig_targets: list[str] | None = None,
    granular: list[dict] | None = None,
    scopes: list[str] | None = None,
    **overrides,
) -> dict:
    page_ids = page_targets if page_targets is not None else [PAGE]
    ig_ids = ig_targets if ig_targets is not None else [IG]
    if granular is None:
        granular = [
            {"scope": "instagram_basic", "target_ids": list(ig_ids)},
            {"scope": "instagram_manage_messages", "target_ids": list(ig_ids)},
            {"scope": "pages_show_list", "target_ids": list(page_ids)},
            {"scope": "pages_manage_metadata", "target_ids": list(page_ids)},
        ]
    data = {
        "is_valid": True,
        "type": "PAGE",
        "app_id": APP_ID,
        "scopes": scopes
        if scopes is not None
        else [
            "instagram_basic",
            "instagram_manage_messages",
            "pages_show_list",
            "pages_manage_metadata",
        ],
        "granular_scopes": granular,
    }
    data.update(overrides)
    return data


def _ig_fallback_handler(
    *,
    debug_data: dict | None = None,
    debug_error: dict | None = None,
    debug_status: int = 400,
    subscribed_fields: list[str] | None = None,
    post_error: dict | None = None,
    me_permissions_status: int = 400,
    ig_node_status: int = 200,
    ig_node_body: dict | None = None,
    ig_node_error: dict | None = None,
):
    seen: list[httpx.Request] = []
    data = debug_data if debug_data is not None else _ig_fallback_debug_data()
    fields = (
        subscribed_fields
        if subscribed_fields is not None
        else ["messages", "messaging_postbacks"]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/debug_token"):
            assert request.url.params.get("input_token") == TOKEN
            assert request.headers.get("Authorization", "").startswith(f"Bearer {APP_ID}|")
            if debug_error is not None:
                return httpx.Response(debug_status, json={"error": debug_error})
            return httpx.Response(200, json={"data": data})
        assert TOKEN not in str(request.url), "access token must never be in a URL"
        assert request.headers.get("Authorization") == f"Bearer {TOKEN}"
        if request.method == "GET" and path.endswith(f"/{PAGE}"):
            return httpx.Response(
                400, json={"error": {"code": 100, "message": PAGES_READ_ENGAGEMENT_ERROR}}
            )
        if request.method == "GET" and path.endswith("/me"):
            return httpx.Response(
                400, json={"error": {"code": 100, "message": PAGES_READ_ENGAGEMENT_ERROR}}
            )
        if request.method == "GET" and path.endswith("/me/permissions"):
            if me_permissions_status >= 400:
                return httpx.Response(
                    me_permissions_status,
                    json={"error": {"code": 100, "message": PAGES_READ_ENGAGEMENT_ERROR}},
                )
            return httpx.Response(200, json={"data": []})
        if request.method == "GET" and path.endswith(f"/{IG}"):
            if ig_node_status >= 400 or ig_node_error is not None:
                return httpx.Response(
                    ig_node_status if ig_node_status >= 400 else 400,
                    json={"error": ig_node_error or {"code": 10, "message": "Permission denied"}},
                )
            return httpx.Response(
                200,
                json=ig_node_body
                if ig_node_body is not None
                else {"id": IG, "username": "voicesnow_test"},
            )
        if path.endswith(f"/{PAGE}/subscribed_apps"):
            if request.method == "POST":
                if post_error is not None:
                    return httpx.Response(400, json={"error": post_error})
                return httpx.Response(200, json={"success": True})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "999", "name": "VoiceNow Test App", "subscribed_fields": fields}
                    ]
                },
            )
        return httpx.Response(404, json={"error": {"code": 100, "message": "unexpected path"}})

    return httpx.MockTransport(handler), seen


def test_verify_instagram_rejects_primary_page_node_id_mismatch(meta_env):
    transport, seen = _verify_handler(page_node_id=OTHER_IG)
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["asset"]["state"] == "failed"
    assert report["asset"]["error"]["kind"] == "invalid_parameter"
    assert report["asset"]["verification_mode"] == "page_node"
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.method == "POST" for req in seen)


def test_verify_instagram_supports_granted_pages_read_engagement(meta_env):
    transport, seen = _verify_handler(
        permissions=[
            {"permission": "instagram_basic", "status": "granted"},
            {"permission": "instagram_manage_messages", "status": "granted"},
            {"permission": "pages_show_list", "status": "granted"},
            {"permission": "pages_manage_metadata", "status": "granted"},
            {"permission": "pages_read_engagement", "status": "granted"},
        ]
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is True
    assert report["verification_mode"] == "page_node"
    assert report["pages_read_engagement_absent"] is False
    assert "pages_read_engagement" in report["permissions"]["granted"]
    assert report["required_subscribed_fields"] == ["messages", "messaging_postbacks"]
    assert not any(req.url.path.endswith("/debug_token") for req in seen)


def _ig_page_node_permissions_handler(
    *,
    debug_data: dict | None = None,
    debug_error: dict | None = None,
    debug_status: int = 400,
):
    seen: list[httpx.Request] = []
    data = debug_data if debug_data is not None else _ig_fallback_debug_data()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/debug_token"):
            assert request.url.params.get("input_token") == TOKEN
            assert request.headers.get("Authorization") == f"Bearer {APP_ID}|{SECRET}"
            if debug_error is not None:
                return httpx.Response(debug_status, json={"error": debug_error})
            return httpx.Response(200, json={"data": data})
        assert TOKEN not in str(request.url)
        assert request.headers.get("Authorization") == f"Bearer {TOKEN}"
        if request.method == "GET" and path.endswith(f"/{PAGE}"):
            return httpx.Response(
                200,
                json={
                    "id": PAGE,
                    "name": "VoiceNow Test Page",
                    "instagram_business_account": {
                        "id": IG,
                        "username": "voicesnow_test",
                    },
                },
            )
        if request.method == "GET" and path.endswith("/me"):
            return httpx.Response(200, json={"id": PAGE, "name": "VoiceNow"})
        if request.method == "GET" and path.endswith("/me/permissions"):
            return httpx.Response(
                400,
                json={"error": {"code": 100, "message": PAGE_TOKEN_PERMISSIONS_ERROR}},
            )
        if path.endswith(f"/{PAGE}/subscribed_apps"):
            if request.method == "POST":
                return httpx.Response(200, json={"success": True})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": APP_ID,
                            "name": "VoiceNow Test App",
                            "subscribed_fields": ["messages", "messaging_postbacks"],
                        }
                    ]
                },
            )
        return httpx.Response(404, json={"error": {"code": 100, "message": "unexpected"}})

    return httpx.MockTransport(handler), seen


def test_verify_instagram_page_node_derives_permissions_from_debug_token(
    meta_env, monkeypatch
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_page_node_permissions_handler()
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is True
    assert report["verification_mode"] == "page_node"
    assert report["pages_read_engagement_absent"] is False
    assert report["asset"]["ok"] is True
    assert report["permissions"]["ok"] is True
    assert report["permissions"]["granted_source"] == "debug_token"
    assert report["permissions"]["missing"] == []
    assert report["subscription"]["ok"] is True
    debug_requests = [req for req in seen if req.url.path.endswith("/debug_token")]
    assert len(debug_requests) == 1
    assert debug_requests[0].url.params["input_token"] == TOKEN
    payload = json.dumps(report)
    for secret in (TOKEN, SECRET, VERIFY):
        assert secret not in payload
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


@pytest.mark.parametrize("missing", ["META_APP_ID", "META_APP_SECRET"])
def test_verify_instagram_page_node_permissions_fails_closed_without_debug_credentials(
    meta_env, monkeypatch, missing
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    monkeypatch.delenv(missing, raising=False)
    transport, seen = _ig_page_node_permissions_handler()
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["verification_mode"] == "page_node"
    assert report["permissions"]["state"] == "failed"
    assert report["permissions"]["error"]["kind"] == "permissions_unverified"
    assert "META_APP_ID" in report["permissions"]["detail"]
    assert "META_APP_SECRET" in report["permissions"]["detail"]
    assert len(report["permissions"]["detail"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["permissions"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS
    assert not any(req.url.path.endswith("/debug_token") for req in seen)
    payload = json.dumps(report)
    assert "invalid_parameter" not in payload
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


def test_verify_instagram_page_node_permissions_fails_closed_when_debug_token_fails(
    meta_env, monkeypatch
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_page_node_permissions_handler(
        debug_error={
            "code": 190,
            "message": f"Invalid OAuth access token {TOKEN} app_secret={SECRET}",
        }
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["permissions"]["state"] == "failed"
    assert report["permissions"]["error"]["kind"] == "debug_token_failed"
    assert any(req.url.path.endswith("/debug_token") for req in seen)
    payload = json.dumps(report)
    for secret in (TOKEN, SECRET, VERIFY):
        assert secret not in payload
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


@pytest.mark.parametrize(
    ("overrides", "kind"),
    [
        ({"is_valid": False}, "token_expired"),
        ({"type": "USER"}, "wrong_asset"),
        ({"app_id": "11111111111111111"}, "app_mismatch"),
        (
            {"scopes": ["instagram_basic", "pages_show_list"]},
            "missing_permission",
        ),
    ],
)
def test_verify_instagram_page_node_permissions_rejects_bad_debug_token_metadata(
    meta_env, monkeypatch, overrides, kind
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, _ = _ig_page_node_permissions_handler(
        debug_data=_ig_fallback_debug_data(**overrides)
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["permissions"]["state"] == "attention"
    assert report["permissions"]["error"]["kind"] == kind
    payload = json.dumps(report)
    for secret in (TOKEN, SECRET, VERIFY):
        assert secret not in payload
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


def test_verify_instagram_page_node_permissions_rejects_saved_app_id_mismatch(
    meta_env, monkeypatch
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_page_node_permissions_handler()
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        app_id="11111111111111111",
        transport=transport,
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["permissions"]["state"] == "attention"
    assert report["permissions"]["error"]["kind"] == "app_mismatch"
    assert not any(req.url.path.endswith("/debug_token") for req in seen)


def test_verify_instagram_fallback_passes_with_debug_token_granular_scopes(
    meta_env, monkeypatch
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_fallback_handler()
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        transport=transport,
        version="v21.0",
        base_url="https://graph.facebook.com",
    )
    assert report["ok"] is True
    assert report["verification_mode"] == "fallback_granular_and_subscription"
    assert report["pages_read_engagement_absent"] is True
    assert report["asset"]["ok"] is True
    assert report["asset"]["verification_mode"] == "fallback_granular_and_subscription"
    assert report["asset"]["pages_read_engagement_absent"] is True
    assert report["asset"]["username"] == "voicesnow_test"
    assert report["asset"]["name"] == "voicesnow_test"
    assert report["asset"]["linked_ig_id"] == IG
    assert report["asset"]["token_asset_id"] == PAGE
    assert report["permissions"]["ok"] is True
    assert report["permissions"]["granted_source"] == "debug_token"
    assert report["subscription"]["ok"] is True
    assert report["subscription"]["required_fields"] == ["messages", "messaging_postbacks"]
    debug_requests = [req for req in seen if req.url.path.endswith("/debug_token")]
    assert len(debug_requests) == 1
    assert debug_requests[0].url.params["input_token"] == TOKEN
    assert not any(req.url.path.endswith("/me/permissions") for req in seen)
    ig_gets = [
        req
        for req in seen
        if req.method == "GET" and req.url.path.endswith(f"/{IG}")
    ]
    assert len(ig_gets) == 1
    assert ig_gets[0].url.params["fields"] == "id,username"
    posts = [req for req in seen if req.method == "POST"]
    assert [req.url.path for req in posts] == [f"/v21.0/{PAGE}/subscribed_apps"]
    assert posts[0].url.params["subscribed_fields"] == "messages,messaging_postbacks"
    assert not any(f"/{IG}/subscribed_apps" in req.url.path for req in seen)
    payload = json.dumps(report)
    for secret in (TOKEN, SECRET, VERIFY):
        assert secret not in payload
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


@pytest.mark.parametrize("missing", ["META_APP_ID", "META_APP_SECRET"])
def test_verify_instagram_fallback_fails_closed_without_debug_credentials(
    meta_env, monkeypatch, missing
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    monkeypatch.delenv(missing, raising=False)
    transport, seen = _ig_fallback_handler()
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["verification_mode"] == "fallback_granular_and_subscription"
    assert report["pages_read_engagement_absent"] is True
    assert report["asset"]["state"] == "failed"
    assert report["asset"]["error"]["kind"] == "pages_read_engagement_required"
    detail = report["asset"]["detail"]
    assert "pages_read_engagement" in detail
    assert "META_APP_ID" in detail and "META_APP_SECRET" in detail
    assert len(detail) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["asset"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS
    assert "pages_read_engagement" in report["asset"]["next_step"]
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.url.path.endswith("/debug_token") for req in seen)
    assert not any(req.method == "POST" for req in seen)
    payload = json.dumps(report)
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


@pytest.mark.parametrize(
    ("case", "kind"),
    [
        ("wrong_page", "wrong_asset"),
        ("extra_page", "wrong_asset"),
        ("missing_page_scope", "wrong_asset"),
        ("wrong_ig", "instagram_mismatch"),
        ("empty_ig", "instagram_mismatch"),
        ("extra_ig", "instagram_mismatch"),
        ("missing_ig_scope", "instagram_mismatch"),
    ],
)
def test_verify_instagram_fallback_granular_scope_fail_closed(
    meta_env, monkeypatch, case, kind
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    granular = [
        {"scope": "instagram_basic", "target_ids": [IG]},
        {"scope": "instagram_manage_messages", "target_ids": [IG]},
        {"scope": "pages_show_list", "target_ids": [PAGE]},
        {"scope": "pages_manage_metadata", "target_ids": [PAGE]},
    ]
    if case == "wrong_page":
        granular[3]["target_ids"] = [OTHER_IG]
    elif case == "extra_page":
        granular[2]["target_ids"] = [PAGE, OTHER_IG]
    elif case == "missing_page_scope":
        granular = [row for row in granular if row["scope"] != "pages_manage_metadata"]
    elif case == "wrong_ig":
        granular[0]["target_ids"] = [OTHER_IG]
    elif case == "empty_ig":
        granular[1]["target_ids"] = []
    elif case == "extra_ig":
        granular[0]["target_ids"] = [IG, OTHER_IG]
    elif case == "missing_ig_scope":
        granular = [row for row in granular if row["scope"] != "instagram_manage_messages"]
    transport, seen = _ig_fallback_handler(
        debug_data=_ig_fallback_debug_data(granular=granular)
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["asset"]["state"] == "attention"
    assert report["asset"]["error"]["kind"] == kind
    assert "granular_scopes" in report["asset"]["detail"]
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.url.path.endswith(f"/{IG}") for req in seen)
    assert not any(req.method == "POST" for req in seen)
    for secret in (TOKEN, SECRET, VERIFY):
        assert secret not in json.dumps(report)


@pytest.mark.parametrize(
    ("overrides", "kind"),
    [
        ({"type": "USER"}, "wrong_asset"),
        ({"is_valid": False}, "token_expired"),
        ({"app_id": "11111111111111111"}, "app_mismatch"),
        (
            {
                "scopes": [
                    "instagram_basic",
                    "pages_show_list",
                    "pages_manage_metadata",
                ]
            },
            "missing_permission",
        ),
    ],
)
def test_verify_instagram_fallback_rejects_bad_debug_token_metadata(
    meta_env, monkeypatch, overrides, kind
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_fallback_handler(
        debug_data=_ig_fallback_debug_data(**overrides)
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["asset"]["state"] == "attention"
    assert report["asset"]["error"]["kind"] == kind
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.method == "POST" for req in seen)
    payload = json.dumps(report)
    for secret in (TOKEN, SECRET, VERIFY):
        assert secret not in payload
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


def test_verify_instagram_fallback_rejects_saved_app_id_mismatch(meta_env, monkeypatch):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_fallback_handler()
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        app_id="11111111111111111",
        transport=transport,
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["asset"]["error"]["kind"] == "app_mismatch"
    assert not any(req.url.path.endswith("/debug_token") for req in seen)


def test_verify_instagram_fallback_wrong_app_secret_fails_without_leak(
    meta_env, monkeypatch
):
    wrong_secret = "fedcba9876543210fedcba9876543210"
    monkeypatch.setenv("META_APP_ID", APP_ID)
    monkeypatch.setenv("META_APP_SECRET", wrong_secret)
    transport, seen = _ig_fallback_handler(
        debug_error={
            "code": 190,
            "message": (
                f"Invalid OAuth access token {TOKEN} app_secret={wrong_secret} "
                f"bare {SECRET} Bearer {APP_ID}|{wrong_secret}"
            ),
        }
    )
    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        verify_token=PER_TENANT_VERIFY,
        transport=transport,
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["asset"]["state"] == "failed"
    assert report["asset"]["error"]["kind"] == "debug_token_failed"
    assert report["asset"]["error"]["http_status"] == 400
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.method == "POST" for req in seen)
    payload = json.dumps(report)
    for secret in (TOKEN, SECRET, wrong_secret, PER_TENANT_VERIFY):
        assert secret not in payload
    assert len(report["asset"]["detail"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["asset"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()


@pytest.mark.parametrize(
    ("handler_kwargs", "kind"),
    [
        ({"ig_node_body": {"id": OTHER_IG, "username": "other"}}, "instagram_mismatch"),
        (
            {"ig_node_status": 400, "ig_node_error": {"code": 10, "message": "Permission denied"}},
            "missing_permission",
        ),
    ],
)
def test_verify_instagram_fallback_ig_node_fail_closed(
    meta_env, monkeypatch, handler_kwargs, kind
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_fallback_handler(**handler_kwargs)
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["asset"]["ok"] is False
    assert report["asset"]["error"]["kind"] == kind
    assert report["permissions"]["state"] == "skipped"
    assert report["subscription"]["state"] == "skipped"
    assert not any(req.method == "POST" for req in seen)
    payload = json.dumps(report)
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()
    assert len(report["asset"]["detail"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["asset"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS


def test_verify_instagram_fallback_subscription_failure_is_social_specific(
    meta_env, monkeypatch
):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    transport, seen = _ig_fallback_handler(
        post_error={"code": 10, "message": "Permission denied for Page subscription"}
    )
    report = verify_social_setup(
        "instagram", IG, TOKEN, page_id=PAGE, transport=transport, version="v21.0"
    )
    assert report["ok"] is False
    assert report["asset"]["ok"] is True
    assert report["asset"]["verification_mode"] == "fallback_granular_and_subscription"
    assert report["permissions"]["ok"] is True
    assert report["subscription"]["state"] == "failed"
    assert any(req.method == "POST" for req in seen)
    payload = json.dumps(report)
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()
    assert len(report["subscription"]["detail"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["subscription"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS


@pytest.mark.parametrize(
    ("error", "kind", "expected_next_step"),
    [
        (
            {"code": 100, "message": "Invalid parameter: linked page id cannot be read"},
            "invalid_parameter",
            "linked Page ID",
        ),
        (
            {"code": 190, "message": "Error validating access token"},
            "token_expired",
            "Instagram account",
        ),
        (
            {"code": 190, "message": "Invalid token format"},
            "invalid_token_format",
            "Page access token",
        ),
        (
            {"code": 10, "message": "Permission denied on this Page"},
            "missing_permission",
            "Instagram and Page permissions",
        ),
    ],
)
def test_verify_instagram_error_copy_is_social_specific(
    meta_env, monkeypatch, error, kind, expected_next_step
):
    monkeypatch.delenv("META_APP_ID", raising=False)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(400, json={"error": error})

    report = verify_social_setup(
        "instagram",
        IG,
        TOKEN,
        page_id=PAGE,
        transport=httpx.MockTransport(handler),
        version="v21.0",
    )
    assert report["ok"] is False
    assert report["asset"]["state"] == "failed"
    assert report["asset"]["error"]["kind"] == kind
    assert expected_next_step in report["asset"]["next_step"]
    payload = json.dumps(report)
    for marker in WHATSAPP_COPY_MARKERS:
        assert marker not in payload.lower()
    assert len(report["asset"]["detail"]) <= MAX_PROVIDER_ERROR_CHARS
    assert len(report["asset"]["next_step"]) <= MAX_PROVIDER_ERROR_CHARS
    assert report["verification_mode"] == "page_node"
    assert report["pages_read_engagement_absent"] is False
    assert not any(req.method == "POST" for req in seen)


# ---------------------------------------------------------------------------
# Store: encrypted token, linked Page ID, pending→active transition, conflicts
# ---------------------------------------------------------------------------


def test_save_binding_encrypts_token_page_and_starts_pending(meta_env, monkeypatch):
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        if "INSERT INTO public.channel_bindings" in sql:
            return TENANT
        return ""

    monkeypatch.setattr(meta_channel, "query", fake_query)
    monkeypatch.setattr(
        meta_social_channel,
        "public_status",
        lambda tenant, channel="messenger": {"connected": True, "verified": False},
    )
    status = meta_social_channel.save_binding(
        TENANT,
        channel="instagram",
        asset_id=IG,
        page_id=PAGE,
        access_token=TOKEN,
        verify_token=VERIFY,
    )
    assert status["connected"] is True
    sql = "\n".join(captured)
    assert TOKEN not in sql
    assert "'pending'" in sql
    assert "encrypted_token" in sql
    assert "page_id" in sql
    assert meta_channel.literal(PAGE) in sql
    assert meta_channel.literal(IG) in sql
    assert meta_channel.literal(VERIFY) in sql
    hex_literals = re.findall(
        r"convert_from\(decode\('([0-9a-f]+)','hex'\),'UTF8'\)", sql
    )
    assert hex_literals
    cipher = Fernet(os.environ["META_TOKEN_ENCRYPTION_KEY"].encode())
    decrypted: list[str] = []
    for value in hex_literals:
        try:
            decrypted.append(cipher.decrypt(bytes.fromhex(value)).decode())
        except Exception:  # noqa: BLE001 — the verify token is stored in clear text
            continue
    assert TOKEN in decrypted


def test_save_binding_instagram_cross_tenant_conflict_leaves_existing_binding_intact(
    meta_env, monkeypatch
):
    other_asset = "17841400000000099"
    rows = {
        ("instagram", other_asset): TENANT,  # caller's current binding
        ("instagram", IG): OTHER_TENANT,  # asset owned by another tenant
    }
    captured: list[str] = []

    def fake_query(sql: str) -> str:
        captured.append(sql)
        if (
            "SELECT tenant_id FROM public.channel_bindings" in sql
            and "LIMIT 1" in sql
        ):
            for (channel, asset), owner in rows.items():
                if (
                    channel == "instagram"
                    and asset == IG
                    and meta_channel.literal(IG) in sql
                ):
                    return owner
            return ""
        if "DELETE FROM public.channel_bindings" in sql:
            rows.pop(("instagram", other_asset), None)
            return ""
        if "INSERT INTO public.channel_bindings" in sql:
            return ""
        return ""

    monkeypatch.setattr(meta_channel, "query", fake_query)
    with pytest.raises(HTTPException) as exc:
        meta_social_channel.save_binding(
            TENANT,
            channel="instagram",
            asset_id=IG,
            page_id=PAGE,
            access_token=TOKEN,
            verify_token=VERIFY,
        )
    assert exc.value.status_code == 409
    assert "account already bound" in str(exc.value.detail)
    assert not any("DELETE FROM public.channel_bindings" in sql for sql in captured)
    assert not any("INSERT INTO public.channel_bindings" in sql for sql in captured)
    assert rows[("instagram", other_asset)] == TENANT
    assert rows[("instagram", IG)] == OTHER_TENANT


@pytest.mark.parametrize(
    "overrides",
    [
        {"page_id": None},
        {"page_id": ""},
        {"page_id": "not-digits"},
        {"asset_id": "not-an-ig-id"},
        {"asset_id": ""},
        {"access_token": "short"},
        {"access_token": "EAA" + "a" * 96},
        {"access_token": "deadbeef" * 20},
        {"verify_token": "line\nbreak"},
        {"verify_token": "x" * 300},
        {"display_name": "x" * 300},
        {"app_id": "abc"},
    ],
)
def test_save_binding_instagram_rejects_invalid_input(meta_env, overrides):
    kwargs = {
        "channel": "instagram",
        "asset_id": IG,
        "page_id": PAGE,
        "access_token": TOKEN,
        "verify_token": VERIFY,
    }
    kwargs.update(overrides)
    with pytest.raises(HTTPException) as exc:
        meta_social_channel.save_binding(TENANT, **kwargs)
    assert exc.value.status_code == 422


def test_public_status_and_binding_for_tenant_include_linked_page_and_ig_id(meta_env, monkeypatch):
    row = {
        "channel": "instagram",
        "external_id": IG,
        "page_id": PAGE,
        "display_name": "voicenow_test",
        "status": "pending",
        "verify_token": VERIFY,
        "app_id": None,
        "verified_at": None,
    }
    monkeypatch.setattr(meta_social_channel, "_row", lambda tenant, channel: row)
    monkeypatch.setattr(meta_channel, "credential_storage_ready", lambda: True)
    status = meta_social_channel.public_status(TENANT, "instagram")
    assert status["connected"] is True
    assert status["page_id"] == PAGE
    assert status["asset_id"] == IG
    assert status["ig_id"] == IG
    assert status["instagram_user_id"] == IG
    assert status["verified"] is False
    assert status["readiness"] == "verification_required"
    binding = meta_social_channel.binding_for_tenant(TENANT, "instagram")
    assert binding is not None
    assert binding["page_id"] == PAGE
    assert binding["external_id"] == IG
    assert binding["asset_id"] == IG
    assert binding["ig_id"] == IG


def test_public_status_unbound_instagram_reports_no_ids(meta_env, monkeypatch):
    monkeypatch.setattr(meta_social_channel, "_row", lambda tenant, channel: None)
    monkeypatch.setattr(meta_channel, "credential_storage_ready", lambda: True)
    status = meta_social_channel.public_status(TENANT, "instagram")
    assert status["connected"] is False
    assert status["readiness"] == "channel_unbound"
    assert status["page_id"] is None
    assert status["ig_id"] is None
    assert status["instagram_user_id"] is None


def test_mark_binding_verified_instagram_promotes_and_demotes(meta_env, monkeypatch):
    captured: list[str] = []
    monkeypatch.setattr(meta_channel, "query", lambda sql: captured.append(sql) or "")
    meta_social_channel.mark_binding_verified(TENANT, verified=True, channel="instagram")
    assert "status='active'" in captured[-1]
    assert "channel=" in captured[-1] and meta_channel.literal("instagram") in captured[-1]
    meta_social_channel.mark_binding_verified(TENANT, verified=False, channel="instagram")
    assert "status='pending'" in captured[-1]


def test_identity_window_helpers_for_instagram():
    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    assert service_window_open(now - timedelta(hours=23, minutes=59), now=now) is True
    assert service_window_open(now - timedelta(hours=24, minutes=1), now=now) is False
    assert service_window_open(None) is False
