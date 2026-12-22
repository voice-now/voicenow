"""In-app WhatsApp Cloud API setup checks against Meta Graph API.

A self-hoster saves their own Meta app (WABA ID, Phone Number ID, encrypted
System User token) in the wizard. Three things are still needed before events
flow, and until now they could only be done by hand or through Meta's MCP
server:

* subscribe **this** app to the WABA (``POST /{waba_id}/subscribed_apps``);
* confirm the number is actually usable (``GET /{phone_number_id}``);
* know the callback URL and the tenant verify token to paste into Meta.

Everything here runs on the backend with the tenant's stored token. The token
only ever travels in the ``Authorization`` header of a request to Meta: it is
never put in a URL, a log line, an exception message or a response body.
``appsecret_proof`` and raw request headers are treated the same way by
:func:`redact_secrets`, which scrubs any string that is about to be surfaced.

Graph failures are mapped to an actionable :class:`GraphProblem` (expired
token, rejected parameter, missing permission); transport failures raise the
typed :class:`~src.providers.base.ProviderUnavailable`.

Split layout (one responsibility per module, all re-exported unchanged below):

  constants  Graph base/version defaults, error codes, patterns, next-step copy
  config     version/base resolution, secret redaction, token shape
  problems   the error-envelope mapping and ``GraphProblem``/``GraphError``
  client     ``force_ipv4_resolution`` and the retrying ``MetaGraphClient``
  checks     the subscription, phone-number and bound-number checks
  verify     ``verify_setup`` and the report it returns

``src.meta_graph_setup`` is not a monkeypatch seam, so it is a real package
rather than an exec-loaded facade; every name that used to live on the single
module stays importable from this path (including the imported modules the API
lock sees, re-exported below).
"""
from __future__ import annotations

# Re-exported imports: ``src.meta_graph_setup.X`` was importable before the split.
import contextlib  # noqa: F401
import errno  # noqa: F401
import logging  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import socket  # noqa: F401
import time  # noqa: F401
from dataclasses import dataclass  # noqa: F401
from datetime import datetime, timezone  # noqa: F401
from typing import Any, Callable  # noqa: F401
from urllib.parse import urlsplit  # noqa: F401

import httpx  # noqa: F401

from src.providers.base import ProviderUnavailable  # noqa: F401

from .checks import (  # noqa: F401
    _blocking,
    _check_numbers,
    _check_phone,
    _check_subscription,
    _checked_at,
    _failed,
    _graph_id,
    _network_step,
    _skipped,
    _step,
    _subscribed_apps,
)
from .client import (  # noqa: F401
    MetaGraphClient,
    force_ipv4_resolution,
    is_address_family_error,
)
from .config import (  # noqa: F401
    graph_base_url,
    graph_version,
    is_valid_access_token,
    redact_secrets,
    token_shape,
)
from .constants import (  # noqa: F401
    ACCESS_TOKEN_MIN_LENGTH,
    ACCESS_TOKEN_PATTERN,
    ACCESS_TOKEN_PREFIX,
    GRAPH_BASE_DEFAULT,
    GRAPH_DEFAULT_VERSION,
    GRAPH_TIMEOUT,
    INVALID_TOKEN_FORMAT_MESSAGE,
    MAX_ERROR_MESSAGE_CHARS,
    PARAMETER_CODES,
    PERMISSION_CODES,
    RATE_LIMIT_CODES,
    RETRY_ATTEMPTS,
    RETRY_BACKOFF_S,
    TOKEN_CODES,
    WEBHOOK_PERMISSION,
    _ADDRESS_FAMILY_ERRNOS,
    _ID_PATTERN,
    _NEXT_STEP_INVALID_TOKEN,
    _NEXT_STEP_NETWORK,
    _NEXT_STEP_PARAMETER,
    _NEXT_STEP_PERMISSION,
    _NEXT_STEP_RATE_LIMIT,
    _NEXT_STEP_TOKEN,
    _NEXT_STEP_UNEXPECTED,
    _TOKEN_FORMAT_MARKERS,
    _VERSION_PATTERN,
    log,
)
from .problems import (  # noqa: F401
    GraphError,
    GraphProblem,
    _as_int,
    _clean,
    _invalid_token_problem,
    _provider_problem,
    _unexpected,
    problem_for_payload,
)
from .verify import verify_setup  # noqa: F401


__all__ = [
    "ACCESS_TOKEN_MIN_LENGTH",
    "ACCESS_TOKEN_PATTERN",
    "ACCESS_TOKEN_PREFIX",
    "GRAPH_BASE_DEFAULT",
    "GRAPH_DEFAULT_VERSION",
    "GraphError",
    "GraphProblem",
    "INVALID_TOKEN_FORMAT_MESSAGE",
    "MetaGraphClient",
    "PARAMETER_CODES",
    "PERMISSION_CODES",
    "RETRY_ATTEMPTS",
    "TOKEN_CODES",
    "WEBHOOK_PERMISSION",
    "force_ipv4_resolution",
    "graph_base_url",
    "graph_version",
    "is_valid_access_token",
    "is_address_family_error",
    "problem_for_payload",
    "redact_secrets",
    "token_shape",
    "verify_setup",
]
