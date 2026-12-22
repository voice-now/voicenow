"""Safe, bounded provider error summaries for Human Inbox delivery failures.

Meta status webhooks carry ``errors`` entries whose text is provider-controlled:
it may include control characters, long details or accidentally pasted
credentials. The Inbox stores a short operator-facing summary in
``inbox_messages.provider_error``, so extraction happens here once with a hard
length ceiling and credential redaction.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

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
            r"(?i)\b(access_token|appsecret_proof|verify_token|hub[._%]?verify[._%]?token|"
            r"token|secret|password|api_?key)\s*[=:]\s*[^\s,;&\"']+"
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


def sanitize_provider_error(
    value: Any, *, limit: int = MAX_PROVIDER_ERROR_CHARS
) -> str | None:
    """Return a single-line, redacted, length-bounded error string or ``None``."""
    if value is None or isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = _CONTROL_RE.sub(" ", str(value))
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    text = _SPACE_RE.sub(" ", text).strip()
    if not text:
        return None
    return text[: max(1, int(limit))].strip() or None


def _entry_summary(entry: Any, *, limit: int) -> str | None:
    if isinstance(entry, Mapping):
        code = sanitize_provider_error(
            entry.get("code") if entry.get("code") is not None else entry.get("subcode"),
            limit=32,
        )
        detail = sanitize_provider_error(entry.get("title"), limit=limit)
        if not detail:
            detail = sanitize_provider_error(entry.get("message"), limit=limit)
        if not detail:
            data = entry.get("error_data")
            if isinstance(data, Mapping):
                detail = sanitize_provider_error(
                    data.get("details") or data.get("detail"), limit=limit
                )
        if not detail:
            detail = sanitize_provider_error(entry.get("description"), limit=limit)
        if code and detail:
            combined = f"{code}: {detail}"
        elif detail:
            combined = detail
        elif code:
            combined = code
        else:
            return None
        return sanitize_provider_error(combined, limit=limit)
    return sanitize_provider_error(entry, limit=limit)


def provider_error_summary(
    errors: Any, *, limit: int = MAX_PROVIDER_ERROR_CHARS
) -> str | None:
    """Extract the first usable Meta ``errors[]`` entry as ``code: detail``."""
    if isinstance(errors, Mapping):
        entries: list[Any] = [errors]
    elif isinstance(errors, (list, tuple)):
        entries = list(errors)
    else:
        entries = [errors] if errors is not None else []
    for entry in entries:
        summary = _entry_summary(entry, limit=limit)
        if summary:
            return summary
    return None


__all__ = [
    "MAX_PROVIDER_ERROR_CHARS",
    "META_ACCESS_TOKEN_RE",
    "provider_error_summary",
    "sanitize_provider_error",
]
