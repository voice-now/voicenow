"""Query-string token redaction for uvicorn access/error log records."""

from __future__ import annotations

import logging

import pytest

from src.unified_server import _RedactUrlTokens


def _access_record(path: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:51234", "GET", path, "1.1", 200),
        None,
    )


def test_uvicorn_access_args_redact_dotted_and_underscore_repeats():
    path = (
        "/api/meta/webhook?hub.mode=subscribe&hub.challenge=1192321540"
        "&hub.verify_token=dotSecretA123&hub_mode=subscribe"
        "&hub_challenge=1192321540&hub_verify_token=underscoreSecretB456"
    )
    record = _access_record(path)
    assert _RedactUrlTokens().filter(record) is True
    message = record.getMessage()
    assert "dotSecretA123" not in message
    assert "underscoreSecretB456" not in message
    assert "hub.verify_token=[redacted]" in message
    assert "hub_verify_token=[redacted]" in message
    assert "hub.challenge=1192321540" in message
    assert "hub.mode=subscribe" in message
    assert "hub_challenge=1192321540" in message


@pytest.mark.parametrize(
    ("parameter", "secret"),
    [
        ("hub.verify_token", "dottedSecret-1"),
        ("hub_verify_token", "underscoreSecret-2"),
        ("verify_token", "bareSecret-3"),
        ("hub%2Everify_token", "encodedDotSecret-4"),
        ("hub%2everify%5Ftoken", "encodedBothSecret-5"),
        ("HUB_VERIFY_TOKEN", "mixedCaseSecret-6"),
        ("Hub.Verify_Token", "mixed-dot-7"),
    ],
)
def test_all_verify_token_parameter_spellings_are_redacted(parameter, secret):
    record = _access_record(
        f"/api/meta/webhook?hub.mode=subscribe&{parameter}={secret}&hub.challenge=42"
    )
    _RedactUrlTokens().filter(record)
    message = record.getMessage()
    assert secret not in message
    assert "hub.challenge=42" in message
    assert "hub.mode=subscribe" in message
    assert "[redacted]" in message


def test_formatted_message_without_args_is_redacted_and_existing_tokens_stay_redacted():
    record = logging.LogRecord(
        "uvicorn.error",
        logging.INFO,
        __file__,
        0,
        "GET /api/meta/webhook?verify_token=rawSecret&access_token=jwtSecret&challenge=keep",
        (),
        None,
    )
    _RedactUrlTokens().filter(record)
    message = record.getMessage()
    assert "rawSecret" not in message
    assert "jwtSecret" not in message
    assert "verify_token=[redacted]" in message
    assert "access_token=[redacted]" in message
    assert "challenge=keep" in message


def test_mapping_args_are_redacted_as_well():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        0,
        "%(path)s %(status)s",
        {"path": "/api/meta/webhook?hub_verify_token=mapSecret&hub.challenge=7", "status": 200},
        None,
    )
    _RedactUrlTokens().filter(record)
    message = record.getMessage()
    assert "mapSecret" not in message
    assert "hub_verify_token=[redacted]" in message
    assert "hub.challenge=7" in message


@pytest.mark.parametrize("prefix", ["EAA", "EAG", "EAZ"])
@pytest.mark.parametrize("length", [23, 223])
def test_uvicorn_logs_redact_long_ea_tokens_and_keep_all_caps_words(prefix, length):
    token = prefix + "b" * (length - len(prefix))
    words = (
        "EARTHQUAKES EAGERNESSES EASTERNMOST EARLY_RETURN EARLY_START "
        "EARTHSHAKING EARTH EAGER EASY"
    )
    record = logging.LogRecord(
        "uvicorn.error",
        logging.INFO,
        __file__,
        0,
        f"provider rejected {token} {words}",
        (),
        None,
    )
    _RedactUrlTokens().filter(record)
    message = record.getMessage()
    assert token not in message
    assert "[redacted]" in message
    assert words in message
