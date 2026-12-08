"""WhatsApp voice notes: upload media → audio message, and download inbound media. No network."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from src.channels import whatsapp_meta as wa
from src.channels.base import ChannelSendError

TOKEN = "graph-test-token"
BINDING = {
    "tenant_id": "11111111-1111-1111-1111-111111111111",
    "phone_number_id": "1234567890",
    "access_token": TOKEN,
}
NOW = datetime.now(timezone.utc)
OGG = b"OggS" + b"\x00" * 64


@pytest.fixture()
def graph(monkeypatch):
    """Record Graph calls; real network is forbidden."""
    calls: dict[str, list] = {"upload": [], "post": [], "get": []}
    state = {
        "upload": (200, {"id": "media-77"}),
        "post": (200, {"messages": [{"id": "wamid.AUDIO"}]}),
        "get": [],
    }

    def post_multipart(url, token, *, files, data, timeout=20.0):
        calls["upload"].append({"url": url, "token": token, "data": dict(data), "files": dict(files)})
        return state["upload"]

    def post_json(url, token, payload, *, timeout=7.0):
        calls["post"].append({"url": url, "token": token, "payload": dict(payload)})
        return state["post"]

    def get_bytes(url, token, *, max_bytes, timeout=15.0):
        calls["get"].append({"url": url, "token": token, "max_bytes": max_bytes})
        result = state["get"].pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(wa, "_post_multipart", post_multipart)
    monkeypatch.setattr(wa, "_post_json", post_json)
    monkeypatch.setattr(wa, "_get_bytes", get_bytes)
    return calls, state


def _send(audio=OGG, *, mime="audio/ogg; codecs=opus", to="+62 811-1222-333", last=NOW, key="wamid.IN"):
    return asyncio.run(
        wa.ADAPTER.send_audio(BINDING, to, audio, mime_type=mime, last_inbound_at=last, idempotency_key=key)
    )


def test_send_audio_uploads_media_then_sends_audio_message(graph):
    calls, _ = graph

    result = _send()

    assert result.ok and result.provider_message_id == "wamid.AUDIO"
    upload = calls["upload"][0]
    assert upload["url"].endswith(f"/{wa.graph_version()}/1234567890/media")
    assert upload["data"] == {"messaging_product": "whatsapp", "type": "audio/ogg"}
    filename, data, mime = upload["files"]["file"]
    assert data == OGG and mime == "audio/ogg" and filename == "voice.ogg"
    message = calls["post"][0]
    assert message["url"].endswith("/1234567890/messages")
    assert message["payload"] == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": "628111222333",
        "type": "audio",
        "audio": {"id": "media-77", "voice": True},
        "biz_opaque_callback_data": hashlib.sha256(b"wamid.IN").hexdigest(),
    }
    assert upload["token"] == message["token"] == TOKEN


def test_module_helper_delegates_to_adapter(graph):
    calls, _ = graph
    result = asyncio.run(
        wa.send_audio(BINDING, "628111222333", OGG, mime_type="audio/mpeg", last_inbound_at=NOW)
    )
    assert result.ok and calls["upload"][0]["data"]["type"] == "audio/mpeg"
    assert "biz_opaque_callback_data" not in calls["post"][0]["payload"]


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"audio": b""}, "empty_audio"),
        ({"audio": b"x" * (wa.MAX_AUDIO_BYTES + 1)}, "audio_too_large"),
        ({"mime": "audio/wav"}, "unsupported_audio_mime"),
        ({"mime": ""}, "unsupported_audio_mime"),
        ({"to": "abc"}, "invalid_recipient"),
    ],
)
def test_invalid_audio_is_rejected_before_any_network(graph, kwargs, code):
    calls, _ = graph
    result = _send(**kwargs)
    assert not result.ok and result.error_code == code
    assert calls["upload"] == [] and calls["post"] == []


def test_closed_service_window_requires_template_without_network(graph):
    calls, _ = graph
    result = _send(last=NOW - timedelta(hours=25))
    assert result.status == "template_required"
    assert calls["upload"] == [] and calls["post"] == []


def test_missing_binding_is_not_enabled(graph):
    calls, _ = graph
    result = asyncio.run(
        wa.ADAPTER.send_audio({}, "628111222333", OGG, mime_type="audio/ogg", last_inbound_at=NOW)
    )
    assert result.status == "not_enabled" and calls["upload"] == []


@pytest.mark.parametrize(
    ("upload", "code", "retryable"),
    [
        ((400, {"error": {"code": 131053, "message": "Media upload error"}}), "131053", False),
        ((503, {}), "http_503", True),
        ((200, {}), "no_media_id", False),
    ],
)
def test_upload_failure_stops_before_message(graph, upload, code, retryable):
    calls, state = graph
    state["upload"] = upload
    result = _send()
    assert not result.ok and result.error_code == code and result.retryable is retryable
    assert calls["post"] == []
    assert TOKEN not in result.detail


def test_upload_network_error_is_retryable_and_hides_token(graph, monkeypatch):
    def boom(*args, **kwargs):
        raise ConnectionError(f"failed with {TOKEN}")

    monkeypatch.setattr(wa, "_post_multipart", boom)
    result = _send()
    assert result.error_code == "network" and result.retryable
    assert TOKEN not in result.detail


def test_message_step_errors_map_like_text(graph):
    _, state = graph
    state["post"] = (400, {"error": {"code": 131047, "message": "Re-engagement message"}})
    assert _send().status == "template_required"


# ---------------------------------------------------------------------------
# Downloading inbound media
# ---------------------------------------------------------------------------


def _download(media_id="media-1", **kwargs):
    return asyncio.run(wa.ADAPTER.download_media(BINDING, media_id, **kwargs))


def test_download_media_resolves_url_then_fetches_bytes(graph):
    calls, state = graph
    url = "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1"
    state["get"] = [
        (200, "application/json", json.dumps({"url": url, "mime_type": "audio/ogg; codecs=opus"}).encode()),
        (200, "audio/ogg", OGG),
    ]

    data, mime = _download()

    assert data == OGG and mime == "audio/ogg; codecs=opus"
    assert calls["get"][0]["url"].endswith(f"/{wa.graph_version()}/media-1")
    assert calls["get"][0]["max_bytes"] == 64_000
    assert calls["get"][1]["url"] == url and calls["get"][1]["max_bytes"] == wa.MAX_AUDIO_BYTES


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.com/steal",
        "http://lookaside.fbsbx.com/x",
        "https://user:pw@lookaside.fbsbx.com/x",
        "https://lookaside.fbsbx.com.evil.io/x",
        "https://lookaside.fbsbx.com:abc/x",
        "https://lookaside.fbsbx.com:8443/x",
        None,
    ],
)
def test_download_never_sends_token_to_untrusted_url(graph, url):
    calls, state = graph
    state["get"] = [(200, "application/json", json.dumps({"url": url}).encode())]
    with pytest.raises(ChannelSendError) as caught:
        _download()
    assert caught.value.code == "media_url_invalid"
    assert len(calls["get"]) == 1  # an untrusted URL is never requested


@pytest.mark.parametrize(
    ("responses", "code"),
    [
        ([(404, "application/json", b'{"error":{"code":100}}')], "media_lookup_failed"),
        ([(200, "application/json", b"not json")], "media_url_invalid"),
        ([ConnectionError("x")], "media_lookup_failed"),
        ([(200, "", b'{"url":"https://lookaside.fbsbx.com/a"}'), ValueError("too big")], "media_too_large"),
        ([(200, "", b'{"url":"https://lookaside.fbsbx.com/a"}'), (403, "", b"")], "media_download_failed"),
    ],
)
def test_download_failures_are_typed(graph, responses, code):
    _, state = graph
    state["get"] = list(responses)
    with pytest.raises(ChannelSendError) as caught:
        _download()
    assert caught.value.code == code
    assert TOKEN not in str(caught.value)


@pytest.mark.parametrize("media_id", ["../../me?fields=access_token", "..", "", "a" * 129])
def test_download_rejects_malformed_media_id(graph, media_id):
    calls, _ = graph
    with pytest.raises(ChannelSendError) as caught:
        _download(media_id)
    assert caught.value.code == "invalid_media" and calls["get"] == []
