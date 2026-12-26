"""Safe, bounded provider error summaries for Human Inbox delivery failures.

Meta status webhooks carry ``errors`` entries whose text is provider-controlled:
it may include control characters, long details or accidentally pasted
credentials. The Inbox stores a short operator-facing summary in
``inbox_messages.provider_error``, so extraction happens here once with a hard
length ceiling and credential redaction.
"""

from __future__ import annotations

import os
import re
from typing import Any, Iterable, Mapping

MAX_PROVIDER_ERROR_CHARS = 240
# Meta access tokens are over 100 characters (usually ~200+). Requiring at
# least 23 characters total keeps ordinary ALL-CAPS words/identifiers such as
# EARTHQUAKES, EARLY_START and EAGERNESSES intact.
META_ACCESS_TOKEN_RE = re.compile(r"\bEA[A-Z][A-Za-z0-9_-]{20,}\b")

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")
_SPACE_RE = re.compile(r"\s+")
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]+"), r"\1 [redacted]"),
    (
        re.compile(
            r"(?i)\b(access_token|appsecret_proof|app[._-]?secret|client[._-]?secret|"
            r"verify_token|hub[._%]?verify[._%]?token|token|secret|password|api_?key)"
            r"\s*[=:]\s*[^\s,;&\"']+"
        ),
        r"\1=[redacted]",
    ),
    (META_ACCESS_TOKEN_RE, "[redacted]"),
    (
        re.compile(r"\b(?:sk|pk|rk|ghp|gho|ghu|ghs|github_pat|xox[baprs])[-_][A-Za-z0-9_-]{12,}\b"),
        "[redacted]",
    ),
    (re.compile(r"\b[A-Za-z0-9+/=_-]{40,}\b"), "[redacted]"),
)


def _configured_secrets() -> tuple[str, ...]:
    """Operator-configured Meta secrets that must never survive an error summary.

    The App secret and webhook verify token are usually bare 32-character or
    URL-safe strings, so a shape-only regex would either miss them or redact
    ordinary words. Reading the configured values lets exact matches be
    scrubbed regardless of how the provider phrased the error.
    """
    names = ("META_APP_SECRET", "META_WEBHOOK_VERIFY_TOKEN")
    values = []
    for name in names:
        value = str(os.environ.get(name, "") or "").strip()
        if len(value) >= 8:
            values.append(value)
    return tuple(values)


def redact_secrets(value: Any, *, secrets: Iterable[str] = ()) -> str:
    """Replace exact supplied/configured secrets then apply shape redaction.

    Returned text is still single-line clean and bounded; callers that need
    the full sanitizer should prefer :func:`sanitize_provider_error`.
    """
    text = str(value or "")
    for secret in (*_configured_secrets(), *secrets):
        if isinstance(secret, str) and len(secret) >= 4:
            text = text.replace(secret, "[redacted]")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def sanitize_provider_error(
    value: Any,
    *,
    limit: int = MAX_PROVIDER_ERROR_CHARS,
    secrets: Iterable[str] = (),
) -> str | None:
    """Return a single-line, redacted, length-bounded error string or ``None``."""
    if value is None or isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = _CONTROL_RE.sub(" ", str(value))
    for secret in (*_configured_secrets(), *secrets):
        if isinstance(secret, str) and len(secret) >= 4:
            text = text.replace(secret, "[redacted]")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    text = _SPACE_RE.sub(" ", text).strip()
    if not text:
        return None
    return text[: max(1, int(limit))].strip() or None


def _entry_summary(entry: Any, *, limit: int, secrets: Iterable[str] = ()) -> str | None:
    if isinstance(entry, Mapping):
        code = sanitize_provider_error(
            entry.get("code") if entry.get("code") is not None else entry.get("subcode"),
            limit=32,
            secrets=secrets,
        )
        detail = sanitize_provider_error(entry.get("title"), limit=limit, secrets=secrets)
        if not detail:
            detail = sanitize_provider_error(entry.get("message"), limit=limit, secrets=secrets)
        if not detail:
            data = entry.get("error_data")
            if isinstance(data, Mapping):
                detail = sanitize_provider_error(
                    data.get("details") or data.get("detail"), limit=limit, secrets=secrets
                )
        if not detail:
            detail = sanitize_provider_error(entry.get("description"), limit=limit, secrets=secrets)
        if code and detail:
            combined = f"{code}: {detail}"
        elif detail:
            combined = detail
        elif code:
            combined = code
        else:
            return None
        return sanitize_provider_error(combined, limit=limit, secrets=secrets)
    return sanitize_provider_error(entry, limit=limit, secrets=secrets)


def provider_error_summary(
    errors: Any,
    *,
    limit: int = MAX_PROVIDER_ERROR_CHARS,
    secrets: Iterable[str] = (),
) -> str | None:
    """Extract the first usable Meta ``errors[]`` entry as ``code: detail``."""
    if isinstance(errors, Mapping):
        entries: list[Any] = [errors]
    elif isinstance(errors, (list, tuple)):
        entries = list(errors)
    else:
        entries = [errors] if errors is not None else []
    for entry in entries:
        summary = _entry_summary(entry, limit=limit, secrets=secrets)
        if summary:
            return summary
    return None


__all__ = [
    "MAX_PROVIDER_ERROR_CHARS",
    "META_ACCESS_TOKEN_RE",
    "provider_error_summary",
    "redact_secrets",
    "sanitize_provider_error",
]
