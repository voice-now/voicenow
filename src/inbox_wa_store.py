"""SQL literal + query helpers for the Human Inbox store (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import src.inbox_wa as _pkg  # late-bound: callers patch these names on the package

from src.inbox_text import number_digits
from src.inbox_wa_errors import InboxError, InboxStoreUnavailable
from src.inbox_wa_schema import _UUID_RE


# ---------------------------------------------------------------------------
# SQL helpers (meniru gaya `meta_channel` supaya escaping konsisten)
# ---------------------------------------------------------------------------


def tenant_uuid(tenant_id: str) -> str:
    value = str(tenant_id or "").strip()
    if not _UUID_RE.match(value):
        raise InboxError("tenant_id must be a UUID")
    return str(UUID(value))


def literal(value: str | None) -> str:
    """String SQL aman via hex (psql -c; bebas escaping/encoding)."""
    if value is None:
        return "NULL"
    return f"convert_from(decode('{str(value).encode().hex()}','hex'),'UTF8')"


def _actor_uuid(value: str | None) -> str | None:
    """Only a real UUID can be stored in ``assignee_id``; anything else is absent."""
    candidate = str(value or "").strip()
    return candidate if _UUID_RE.fullmatch(candidate) else None


def jsonb(value: Any) -> str:
    return literal(json.dumps(value, ensure_ascii=False, default=str)) + "::jsonb"


def timestamp(value: datetime | None) -> str:
    if value is None:
        return "NULL"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return literal(value.astimezone(timezone.utc).isoformat()) + "::timestamptz"


def _query(sql: str) -> str:
    from src.control_plane import db

    try:
        return db.psql_service(sql)
    except db.DatabaseError as exc:
        raise InboxStoreUnavailable("human inbox store unavailable") from exc


def _json(sql: str, default: Any) -> Any:
    raw = _pkg._query(sql).strip()
    if not raw or raw == "null":
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise InboxStoreUnavailable("human inbox store returned invalid payload") from None


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def conversation_id_of(sender: str) -> str:
    """Identitas percakapan: digit nomor (E.164 tanpa ``+``), fallback id provider."""
    digits = number_digits(sender)
    return digits or str(sender or "").strip()
