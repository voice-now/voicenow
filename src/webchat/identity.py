"""Visitor identity and message size caps (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

import os
from typing import Any

from src.webchat.constants import (
    DEFAULT_MAX_MESSAGE_CHARS,
    _MESSAGE_ID_RE,
    _SESSION_RE,
    _SITE_KEY_RE,
)


# ---------------------------------------------------------------------------
# Visitor identity
# ---------------------------------------------------------------------------


def valid_site_key(value: Any) -> bool:
    return bool(_SITE_KEY_RE.fullmatch(str(value or "")))


def valid_session_id(value: Any) -> bool:
    return bool(_SESSION_RE.fullmatch(str(value or "")))


def valid_message_id(value: Any) -> bool:
    return bool(_MESSAGE_ID_RE.fullmatch(str(value or "")))


def conversation_id(site_key: str, session_id: str) -> str:
    """Inbox conversation id: site-scoped so two sites cannot collide."""
    return f"{site_key}:{session_id}"


def max_message_chars() -> int:
    raw = os.environ.get("WEBCHAT_MAX_MESSAGE_CHARS", "").strip()
    try:
        return max(200, min(int(raw), 4096)) if raw else DEFAULT_MAX_MESSAGE_CHARS
    except ValueError:
        return DEFAULT_MAX_MESSAGE_CHARS
