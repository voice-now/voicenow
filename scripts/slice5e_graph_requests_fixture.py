#!/usr/bin/env python3
"""Print a stable JSON lock of every outbound Meta Graph request slice 5e builds.

Usage::

    python scripts/slice5e_graph_requests_fixture.py [output.json]

For a fixed set of inputs the lock records what each module would send to Meta:
HTTP method, path, query parameters (sorted), JSON body (sorted) and headers
with secrets redacted. It covers the requests the split modules and the wizard
paths that share their Graph layer build:

* ``POST/GET /{waba_id}/subscribed_apps`` (``meta_graph_setup``, ``meta_onboarding.subscribe``)
* ``POST/GET /{app_id}/subscriptions`` (``meta_onboarding.webhook``)
* ``GET /{waba_id}/phone_numbers`` and ``GET /{phone_number_id}`` (``meta_graph_setup``)
* ``GET /me/businesses`` / assigned-WABA discovery edges (``meta_onboarding.discover``)
* ``POST /{phone_number_id}/register`` (``meta_onboarding.steps``)
* ``GET /debug_token`` (``meta_onboarding.verify``)
* ``POST /{phone_number_id}/messages``, ``POST /{phone_number_id}/media``,
  ``GET /{media_id}`` and ``POST /{phone_number_id}/calls`` (``src.channels.whatsapp_meta``)

Everything runs against ``httpx.MockTransport`` or a patched network point: no
call reaches graph.facebook.com, and the token is a fixture shape no live API
would accept. Two runs — before and after the split — must print identical JSON.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TENANT_ID = "11111111-1111-1111-1111-111111111111"
APP_ID = "123456789012345"
BUSINESS_ID = "555555555555555"
WABA_ID = "222222222222222"
PHONE_ID = "333333333333333"
MEDIA_ID = "987654321098765"
ACCESS_TOKEN = "EAA" + "fixture-shape-not-a-real-token-" * 6
APP_SECRET = "fixture-app-secret-value"
VERIFY_TOKEN = "fixture-tenant-verify-token"
PIN = "123456"
GRAPH_VERSION = "v21.0"
GRAPH_BASE = "https://graph.fixture.invalid"
SCOPE = f"/{GRAPH_VERSION}"
MEDIA_URL = "https://lookaside.fbsbx.com/whatsapp_business/attachments/fixture-media"

AUDIO = b"OggS-fixture-voice-note-bytes"
PHONE_BODY = "+62 812 0000 1111"


def _redact(value: str) -> str:
    out = str(value).replace(ACCESS_TOKEN, "[redacted]").replace(APP_SECRET, "[redacted]")
    out = re.sub(r"(?i)(appsecret_proof|access_token|input_token)=[^&\s\"']+", r"\1=[redacted]", out)
    return re.sub(r"(?i)bearer\s+[^,\s]+", "Bearer [redacted]", out)


def _redact_value(value):
    """Redact secret-shaped strings anywhere in a recorded query/body value."""
    if isinstance(value, str):
        return _redact(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _redact_value(item) for key, item in value.items()}
    return value


def _json_body(request: httpx.Request) -> object:
    raw = request.content
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return {"non_json_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _row(request: httpx.Request) -> dict:
    split = urlsplit(str(request.url))
    query = sorted([key, _redact(value)] for key, value in request.url.params.multi_items())
    return {
        "method": request.method,
        "path": split.path,
        "query": query,
        "body": _redact_value(_json_body(request)),
        "headers": {key.lower(): _redact(value) for key, value in sorted(request.headers.items())},
    }


class RecordingTransport:
    """``httpx.MockTransport`` handler that records and answers every request."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.rows.append(_row(request))
        return httpx.Response(200, json=_stub_payload(request))

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _stub_payload(request: httpx.Request) -> dict:
    path = request.url.path
    if path == f"{SCOPE}/{APP_ID}/subscriptions":
        return {
            "data": [
                {
                    "object": "whatsapp_business_account",
                    "callback_url": "https://voice.fixture.invalid/api/meta/webhook",
                    "active": True,
                    "fields": [{"name": "messages"}, {"name": "calls"}],
                }
            ]
        }
    if path == f"{SCOPE}/{APP_ID}/subscriptions" or path.endswith("/subscriptions"):
        return {"success": True}
    if path == f"{SCOPE}/{WABA_ID}/subscribed_apps":
        return {
            "data": [
                {
                    "whatsapp_business_api_data": {
                        "id": APP_ID,
                        "name": "Voice Now Fixture",
                        "link": "https://example.invalid/app",
                    }
                }
            ]
        }
    if path == f"{SCOPE}/{WABA_ID}/phone_numbers":
        return {
            "data": [
                {
                    "id": PHONE_ID,
                    "display_phone_number": PHONE_BODY,
                    "verified_name": "Voice Now Fixture",
                    "quality_rating": "GREEN",
                    "status": "CONNECTED",
                }
            ]
        }
    if path == f"{SCOPE}/{PHONE_ID}":
        return {
            "display_phone_number": PHONE_BODY,
            "verified_name": "Voice Now Fixture",
            "quality_rating": "GREEN",
            "code_verification_status": "VERIFIED",
        }
    if path == f"{SCOPE}/me/businesses":
        return {"data": [{"id": BUSINESS_ID, "name": "Fixture Business"}]}
    if path == f"{SCOPE}/{BUSINESS_ID}/owned_whatsapp_business_accounts":
        return {"data": [{"id": WABA_ID, "name": "Fixture WABA"}]}
    if path == f"{SCOPE}/{BUSINESS_ID}/client_whatsapp_business_accounts":
        return {"data": []}
    if path == f"{SCOPE}/me/assigned_whatsapp_business_accounts":
        return {"data": [{"id": WABA_ID, "name": "Fixture WABA"}]}
    if path == f"{SCOPE}/debug_token":
        return {
            "data": {
                "app_id": APP_ID,
                "is_valid": True,
                "expires_at": 1900000000,
                "scopes": ["whatsapp_business_management", "whatsapp_business_messaging"],
                "type": "SYSTEM_USER",
            }
        }
    return {"success": True}


def _graph_cases() -> list[dict]:
    from src import meta_graph_setup
    from src.meta_onboarding import discover, steps, subscribe, verify, webhook

    cases: list[dict] = []

    # -- meta_graph_setup.verify_setup: subscribe (write) and read-only poll --
    for subscribe_enabled in (True, False):
        recorder = RecordingTransport()
        report = meta_graph_setup.verify_setup(
            waba_id=WABA_ID,
            phone_number_id=PHONE_ID,
            token=ACCESS_TOKEN,
            app_id=APP_ID,
            subscribe=subscribe_enabled,
            transport=recorder.transport(),
            sleep=lambda seconds: None,
            now=_fixed_now(),
        )
        cases.append(
            {
                "case": f"meta_graph_setup.verify_setup subscribe={subscribe_enabled}",
                "requests": recorder.rows,
                "result": report,
            }
        )

    recorder = RecordingTransport()
    client = meta_graph_setup.MetaGraphClient(ACCESS_TOKEN, transport=recorder.transport())

    # -- meta_onboarding.subscribe.link: POST/GET subscribed_apps -----------
    link = subscribe.link(client, WABA_ID, APP_ID)
    cases.append(
        {
            "case": "meta_onboarding.subscribe.link",
            "requests": recorder.rows,
            "result": link.public(),
        }
    )

    # -- meta_onboarding.webhook.register: POST/GET subscriptions ----------
    recorder = RecordingTransport()
    client = meta_graph_setup.MetaGraphClient(ACCESS_TOKEN, transport=recorder.transport())
    result = webhook.register(
        client,
        APP_ID,
        callback="https://voice.fixture.invalid/api/meta/webhook",
        verify_token=VERIFY_TOKEN,
    )
    cases.append(
        {
            "case": "meta_onboarding.webhook.register",
            "requests": recorder.rows,
            "result": {
                "registered": result.registered,
                "pending": result.pending,
                "callback_url": result.callback_url,
                "fields": list(result.fields),
                "problem": result.problem.as_dict() if result.problem else None,
            },
        }
    )

    # -- meta_onboarding.verify.debug_token --------------------------------
    recorder = RecordingTransport()
    info = verify.debug_token(
        APP_ID,
        APP_SECRET,
        ACCESS_TOKEN,
        transport=recorder.transport(),
        base_url=GRAPH_BASE,
        version=GRAPH_VERSION,
    )
    cases.append(
        {
            "case": "meta_onboarding.verify.debug_token",
            "requests": recorder.rows,
            "result": info.public(),
        }
    )

    # -- meta_onboarding.discover.discover --------------------------------
    recorder = RecordingTransport()
    client = meta_graph_setup.MetaGraphClient(ACCESS_TOKEN, transport=recorder.transport())
    discovery = discover.discover(client, phone_number_id=PHONE_ID)
    cases.append(
        {
            "case": "meta_onboarding.discover.discover",
            "requests": recorder.rows,
            "result": discovery.public(),
        }
    )

    # -- meta_onboarding.steps.register_number ----------------------------
    recorder = RecordingTransport()
    cases.append(
        {
            "case": "meta_onboarding.steps.register_number",
            "requests": recorder.rows,
            "result": _register_number(steps, recorder.transport()),
        }
    )
    return cases


def _fixed_now():
    from datetime import datetime, timezone

    return datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def _register_number(steps, transport: httpx.BaseTransport) -> dict:
    """Run the real register step with the wizard's store/state seams faked."""
    saved = SimpleNamespace(
        public=lambda: {"stage": "number_ready"},
        payload={},
        at_least=lambda stage: True,
    )

    class _State:
        @staticmethod
        def load(tenant_id):
            return saved

        @staticmethod
        def advance(tenant_id, stage, *, payload=None):
            return saved

    class _Store:
        @staticmethod
        def binding_for(tenant_id):
            return {"phone_number_id": PHONE_ID}

        @staticmethod
        def token_for(tenant_id):
            return ACCESS_TOKEN

    originals = (steps.state_mod, steps.store, steps.transport)
    steps.state_mod, steps.store, steps.transport = _State, _Store, lambda: transport
    try:
        return steps.register_number(TENANT_ID, PIN)
    finally:
        steps.state_mod, steps.store, steps.transport = originals


def _adapter_cases() -> list[dict]:
    import asyncio
    from datetime import datetime, timezone

    import src.channels.whatsapp_meta as wa

    binding = {
        "tenant_id": TENANT_ID,
        "phone_number_id": PHONE_ID,
        "waba_id": WABA_ID,
        "access_token": ACCESS_TOKEN,
        "mode": "standard",
    }
    last_inbound = datetime(2026, 1, 2, 3, 0, 0, tzinfo=timezone.utc)

    originals = (wa._post_json, wa._post_multipart, wa._get_bytes, wa.service_window_open)
    records: list[dict] = []

    def post_json(url, token, payload, *, timeout=7.0):
        records.append(_adapter_row("POST", url, body=dict(payload), token=token))
        return 200, {"success": True, "messages": [{"id": "wamid.FIXTURE.OUT"}]}

    def post_multipart(url, token, *, files, data, timeout=20.0):
        encoded = {}
        for name, (filename, content, content_type) in files.items():
            encoded[name] = {
                "filename": filename,
                "content_type": content_type,
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        records.append(
            _adapter_row(
                "POST", url, body={"files": encoded, "data": dict(data)}, token=token
            )
        )
        return 200, {"id": MEDIA_ID}

    def get_bytes(url, token, *, max_bytes, timeout=15.0):
        records.append(
            _adapter_row("GET", url, body={"max_bytes": max_bytes}, token=token)
        )
        if url == MEDIA_URL:
            return 200, "audio/ogg", AUDIO
        return 200, "application/json", json.dumps(
            {"url": MEDIA_URL, "mime_type": "audio/ogg"}
        ).encode()

    def window(last_inbound_at, *, now=None):
        return last_inbound_at is not None

    cases: list[dict] = []

    def run(name: str, call):
        del records[:]
        result = asyncio.run(call())
        if hasattr(result, "to_payload"):
            rendered = result.to_payload()
        elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], (bytes, bytearray)):
            # download_media returns (bytes, mime): hash the payload, never print it.
            rendered = {
                "size": len(result[0]),
                "sha256": hashlib.sha256(bytes(result[0])).hexdigest(),
                "mime_type": result[1],
            }
        else:
            rendered = result
        cases.append(
            {
                "case": name,
                "requests": list(records),
                "result": rendered,
            }
        )

    wa._post_json, wa._post_multipart, wa._get_bytes, wa.service_window_open = (
        post_json,
        post_multipart,
        get_bytes,
        window,
    )
    os.environ["META_CALLING_ENABLED"] = "1"
    try:
        run(
            "whatsapp_meta.send_text",
            lambda: wa.ADAPTER.send_text(
                binding,
                "+62 811-2223-3344",
                "Halo dari fixture",
                last_inbound_at=last_inbound,
                idempotency_key="evt-text-1",
            ),
        )
        run(
            "whatsapp_meta.send_audio",
            lambda: wa.ADAPTER.send_audio(
                binding,
                "+62 811-2223-3344",
                AUDIO,
                mime_type="audio/ogg; codecs=opus",
                last_inbound_at=last_inbound,
                idempotency_key="evt-audio-1",
            ),
        )
        run(
            "whatsapp_meta.download_media",
            lambda: wa.ADAPTER.download_media(binding, MEDIA_ID, max_bytes=16384),
        )
        run(
            "whatsapp_meta.answer_call",
            lambda: wa.ADAPTER.answer_call(
                binding,
                "call-fixture-1",
                sdp_answer="v=0 fixture sdp answer",
                action="accept",
            ),
        )
        # A closed 24-hour window must build no request at all.
        wa.service_window_open = lambda last_inbound_at, *, now=None: False
        run(
            "whatsapp_meta.send_text window closed",
            lambda: wa.ADAPTER.send_text(binding, "+62 811-2223-3344", "Halo"),
        )
    finally:
        wa._post_json, wa._post_multipart, wa._get_bytes, wa.service_window_open = originals
        os.environ.pop("META_CALLING_ENABLED", None)
    return cases


def _adapter_row(method: str, url: str, *, body: dict, token: str) -> dict:
    split = urlsplit(url)
    return {
        "method": method,
        "path": split.path,
        "query": sorted(
            [key, _redact(value)] for key, value in httpx.QueryParams(split.query).multi_items()
        ),
        "body": _redact_value(body),
        "headers": {"authorization": _redact(f"Bearer {token}")},
    }


def build() -> dict:
    os.environ["META_GRAPH_VERSION"] = GRAPH_VERSION
    os.environ["META_GRAPH_BASE_URL"] = GRAPH_BASE
    return {
        "graph_version": GRAPH_VERSION,
        "graph_base_url": GRAPH_BASE,
        "graph": _graph_cases(),
        "adapter": _adapter_cases(),
    }


def main(argv: list[str]) -> int:
    payload = build()
    text = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True)
    if len(argv) > 1:
        Path(argv[1]).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
