"""Configuration defaults for the web chat channel (dulu di :mod:`src.webchat`)."""

from __future__ import annotations

import re


DEFAULT_SITE_KEY = "site-local"
DEFAULT_DISPLAY_NAME = "This business"
DEFAULT_GREETING = "Hi! Ask a question and the assistant will answer here."
DEFAULT_MAX_MESSAGE_CHARS = 2000
DEFAULT_RATE_LIMIT_PER_MINUTE = 20
DEFAULT_RATE_LIMIT_PER_IP_PER_MINUTE = 60
STREAM_BUFFER_SIZE = 100

_SITE_KEY_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_MESSAGE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-\[\]:]+$")

NEUTRAL_REPLY = (
    "Thanks for your message. A team member will follow up with you here shortly."
)
"""Shown to the visitor when the gate stops the AI. It never names the reason."""
