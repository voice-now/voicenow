"""Runtime log-leak regression tests for Meta ``debug_token`` calls.

``httpx`` logs the full request URL at INFO. Uvicorn runs at INFO, so a
``GET /debug_token?input_token=<Page token>`` call leaked the real Page token
into container logs. Both the central server and the Meta modules raise the
``httpx``/``httpcore`` loggers to WARNING; these tests capture root-level INFO
logs during real verify calls and assert no token or app secret appears.
"""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from src.meta_onboarding import verify as onboarding_verify
from src.meta_social_setup import verify_social_setup

PAGE = "123456789012345"
IG = "17841400000000000"
TOKEN = "EAG" + "b" * 150
SECRET = "ab" * 16
VERIFY = "vn-verify-log-leak-0123456789"
APP_ID = "30013707161549132"
PAGES_READ_ENGAGEMENT_ERROR = (
    "(#100) This endpoint requires the 'pages_read_engagement' permission."
)
PERMISSIONS_NONEXISTING_ERROR = "(#100) Tried accessing nonexisting field (permissions)"


@pytest.fixture()
def meta_env(monkeypatch):
    monkeypatch.setenv("META_APP_ID", APP_ID)
    monkeypatch.setenv("META_APP_SECRET", SECRET)
    monkeypatch.setenv("META_WEBHOOK_VERIFY_TOKEN", VERIFY)
    monkeypatch.setenv("META_GRAPH_BASE_URL", "https://graph.facebook.com")
    monkeypatch.setenv("META_GRAPH_VERSION", "v27.0")


def _debug_payload(channel: str) -> dict:
    scopes = (
        ["instagram_basic", "instagram_manage_messages", "pages_show_list", "pages_manage_metadata"]
        if channel == "instagram"
        else ["pages_show_list", "pages_manage_metadata", "pages_messaging"]
    )
    return {
        "data": {
            "is_valid": True,
            "type": "PAGE",
            "app_id": APP_ID,
            "scopes": scopes,
            "granular_scopes": [
                {
                    "scope": scope,
                    "target_ids": [
                        IG
                        if channel == "instagram"
                        and scope in {"instagram_basic", "instagram_manage_messages"}
                        else PAGE
                    ],
                }
                for scope in scopes
            ],
        }
    }


def _verify_transport(channel: str, scenario: str) -> tuple[httpx.MockTransport, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/debug_token"):
            assert request.url.params.get("input_token") == TOKEN
            assert request.headers.get("Authorization") == f"Bearer {APP_ID}|{SECRET}"
            return httpx.Response(200, json=_debug_payload(channel))
        assert TOKEN not in str(request.url)
        if scenario == "fallback":
            if path.endswith(f"/{PAGE}") or path.endswith("/me"):
                return httpx.Response(
                    400,
                    json={"error": {"code": 100, "message": PAGES_READ_ENGAGEMENT_ERROR}},
                )
            if path.endswith(f"/{IG}"):
                return httpx.Response(200, json={"id": IG, "username": "voicesnow_test"})
        else:
            if path.endswith(f"/{PAGE}"):
                body = {"id": PAGE, "name": "VoiceNow Test Page"}
                if channel == "instagram":
                    body["instagram_business_account"] = {
                        "id": IG,
                        "username": "voicesnow_test",
                    }
                return httpx.Response(200, json=body)
            if path.endswith("/me"):
                return httpx.Response(200, json={"id": PAGE, "name": "VoiceNow"})
            if path.endswith("/me/permissions"):
                return httpx.Response(
                    400,
                    json={"error": {"code": 100, "message": PERMISSIONS_NONEXISTING_ERROR}},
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


@pytest.mark.parametrize("channel", ["messenger", "instagram"])
@pytest.mark.parametrize("scenario", ["fallback", "page_node_permissions"])
def test_verify_debug_token_does_not_leak_token_or_secret_into_root_info_logs(
    meta_env, caplog, channel, scenario
):
    transport, seen = _verify_transport(channel, scenario)
    with caplog.at_level(logging.INFO):
        logging.getLogger("test.root_probe").info("root-info-capture-active")
        report = verify_social_setup(
            channel,
            IG if channel == "instagram" else PAGE,
            TOKEN,
            page_id=PAGE if channel == "instagram" else None,
            transport=transport,
            version="v27.0",
            base_url="https://graph.facebook.com",
        )

    assert report["ok"] is True
    # The root INFO capture works (normal app logging is not disabled).
    assert "root-info-capture-active" in caplog.text
    assert any(req.url.path.endswith("/debug_token") for req in seen)
    assert TOKEN not in caplog.text
    assert SECRET not in caplog.text
    assert "input_token" not in caplog.text
    assert "EAG" not in caplog.text
    assert TOKEN not in json.dumps(report)
    assert SECRET not in json.dumps(report)


def test_onboarding_debug_token_does_not_leak_token_or_secret_into_root_info_logs(
    meta_env, caplog
):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.params.get("input_token") == TOKEN
        assert request.headers.get("Authorization") == f"Bearer {APP_ID}|{SECRET}"
        return httpx.Response(
            200,
            json={
                "data": {
                    "is_valid": True,
                    "expires_at": 0,
                    "scopes": ["pages_show_list"],
                    "type": "PAGE",
                }
            },
        )

    with caplog.at_level(logging.INFO):
        logging.getLogger("test.root_probe").info("root-info-capture-active")
        info = onboarding_verify.debug_token(
            APP_ID,
            SECRET,
            TOKEN,
            transport=httpx.MockTransport(handler),
            base_url="https://graph.facebook.com",
            version="v27.0",
        )

    assert info.is_valid is True
    assert "root-info-capture-active" in caplog.text
    assert any(req.url.path.endswith("/debug_token") for req in seen)
    assert TOKEN not in caplog.text
    assert SECRET not in caplog.text
    assert "input_token" not in caplog.text


def test_central_server_and_meta_modules_raise_http_client_loggers() -> None:
    from src import meta_onboarding, meta_social_setup, unified_server

    helpers = (
        meta_social_setup._silence_http_client_logs,
        unified_server._silence_http_client_logs,
    )
    for helper in helpers:
        logging.getLogger("httpx").setLevel(logging.INFO)
        logging.getLogger("httpcore").setLevel(logging.INFO)
        helper()
        assert logging.getLogger("httpx").level == logging.WARNING
        assert logging.getLogger("httpcore").level == logging.WARNING

    logging.getLogger("httpx").setLevel(logging.INFO)
    logging.getLogger("httpcore").setLevel(logging.INFO)
    meta_onboarding.verify._silence_http_client_logs()
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
