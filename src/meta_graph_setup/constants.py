"""Constants, patterns and operator-facing copy for the Meta Graph setup checks.

One responsibility per module; see :mod:`src.meta_graph_setup`.
"""
from __future__ import annotations

import errno
import logging
import re

import httpx


# Same logger name the single module used: operator log lines are unchanged.
log = logging.getLogger("src.meta_graph_setup")

GRAPH_BASE_DEFAULT = "https://graph.facebook.com"
# Default version follows `.env.example`; an operator can pin another one with
# META_GRAPH_VERSION (validated below so env input cannot inject a URL).
GRAPH_DEFAULT_VERSION = "v21.0"
GRAPH_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
# Bounded retry, 5xx responses only: a rejected request (4xx) is never retried.
RETRY_ATTEMPTS = 3
RETRY_BACKOFF_S = 0.2
MAX_ERROR_MESSAGE_CHARS = 300

# The permission a WABA-level subscription and account read needs.
WEBHOOK_PERMISSION = "whatsapp_business_management"

# Graph error codes with a distinct remedy (see docs/setup/whatsapp-manual.md).
TOKEN_CODES = frozenset({190})
PARAMETER_CODES = frozenset({100})
PERMISSION_CODES = frozenset({200, 10})
# Meta's two throttling codes. They are retryable, unlike a rejected parameter.
RATE_LIMIT_CODES = frozenset({4, 613})

# A Meta user/system-user token starts with ``EA`` followed by an uppercase
# ASCII letter (legacy ``EAA``, modern ``EAG``) and is far longer than the
# 32-character app secret or webhook verify token a self-hoster sometimes
# pastes instead. The shape is checked before spending a Graph round trip and
# the value itself is never echoed.
ACCESS_TOKEN_PREFIX = "EA"
ACCESS_TOKEN_PATTERN = re.compile(r"EA[A-Z][A-Za-z0-9_-]*")
ACCESS_TOKEN_MIN_LENGTH = 100
INVALID_TOKEN_FORMAT_MESSAGE = (
    "This is not a WhatsApp access token. An access token starts with `EA` "
    "(such as `EAA` or `EAG`), is over 100 characters (about 200), and uses only "
    "letters, digits, `_` or `-`; a 32-character value is an app secret or a verify token."
)
# Graph code 190 covers both expired tokens and a value Meta cannot parse at all.
_TOKEN_FORMAT_MARKERS = ("cannot parse access token", "invalid token format")
# Errors that mean "this host has no route for the address family we tried".
_ADDRESS_FAMILY_ERRNOS = frozenset({errno.ENETUNREACH})

_VERSION_PATTERN = re.compile(r"v[0-9]{1,3}\.[0-9]{1,2}")
_ID_PATTERN = re.compile(r"[0-9]{1,32}")

_NEXT_STEP_TOKEN = (
    "In Business Settings → System users, generate a new "
    "System User token with whatsapp_business_management and "
    "whatsapp_business_messaging, then save it again in the wizard."
)
_NEXT_STEP_INVALID_TOKEN = (
    "Paste the token from Meta app dashboard → Use cases → Connect with customers "
    "through WhatsApp → Step 1. Try it out → Generate access token (valid ~24 h, fine "
    "for a test). For a permanent token use Business Settings → System users → your "
    "user → Generate token with whatsapp_business_messaging and "
    "whatsapp_business_management."
)
_NEXT_STEP_PARAMETER = (
    "Compare the App ID, WABA ID and Phone Number ID with Meta Business Suite and "
    "WhatsApp Manager, then save the corrected value in the wizard."
)
_NEXT_STEP_PERMISSION = (
    "Grant {permission} to the System User in Meta Business Settings, generate a new "
    "token, and save it again in the wizard."
)
_NEXT_STEP_NETWORK = (
    "Check that this server can reach graph.facebook.com over HTTPS (egress firewall "
    "or proxy), then re-check."
)
_NEXT_STEP_RATE_LIMIT = (
    "Meta is throttling this app. Wait a few minutes, then press the same button again. "
    "Sending fewer requests at once avoids the limit."
)
_NEXT_STEP_UNEXPECTED = (
    "Re-check once. If Meta keeps answering differently from its documented payload, "
    "pin the Graph version with META_GRAPH_VERSION and report the response."
)
