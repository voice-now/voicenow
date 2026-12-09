"""Scoped agent tokens for the tenant MCP endpoint (``/api/mcp``).

A business owner creates one of these in Settings and pastes it into their own
AI agent (Claude Code/Desktop, Codex, ChatGPT). The agent then calls the
VoiceNow MCP server to finish WhatsApp setup while it also talks to Meta's
WhatsApp Business Tools MCP server.

Design rules:

* **Show once.** :func:`create` returns the plain token to the caller exactly
  once; only its SHA-256 hex digest reaches Postgres. :func:`verify` hashes the
  presented value and looks the row up, so a database read cannot recover a
  working credential.
* **Least privilege.** Scopes are ``read``, ``channels:write`` and
  ``flows:publish``. A new token defaults to ``read`` + ``channels:write``;
  ``flows:publish`` must be asked for explicitly. The MCP tools refuse a call
  whose scope the token does not carry.
* **Revocable and expirable.** ``revoked_at`` stops a token immediately;
  ``expires_at`` is optional and compared here, in UTC, so a test does not
  depend on the database clock.
* **One audit row per call.** :func:`record_call` writes tenant, tool, actor
  token id and outcome, and never raises: a logging failure must not break a
  tool call. The WhatsApp access token is never written anywhere by this module.

Tables come from ``migrations/0009_agent_mcp.sql``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException

from src import meta_channel

log = logging.getLogger(__name__)

TOKEN_PREFIX = "vna_"
TOKEN_BYTES = 32
MAX_TOKEN_CHARS = 96
NAME_MAX_CHARS = 60
MAX_EXPIRY_DAYS = 365

SCOPES: tuple[str, ...] = ("read", "channels:write", "flows:publish")
DEFAULT_SCOPES: tuple[str, ...] = ("read", "channels:write")
_OUTCOMES = ("ok", "denied", "error")

_TOKEN_SHAPE = re.compile(r"^vna_[A-Za-z0-9_-]{16,80}$")


def available_scopes() -> list[str]:
    """Every scope the dashboard may grant."""
    return list(SCOPES)


def default_scopes() -> list[str]:
    """Scopes a new token gets when the caller does not choose."""
    return list(DEFAULT_SCOPES)


def mint_token() -> str:
    """Return a fresh plain token. It is never persisted by this helper."""
    return TOKEN_PREFIX + secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(raw: str) -> str:
    """SHA-256 hex digest of a presented token (the only stored form)."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def token_hint(raw: str) -> str:
    """Short, non-secret identifier shown in the dashboard token list."""
    body = raw[len(TOKEN_PREFIX):] if raw.startswith(TOKEN_PREFIX) else raw
    return body[:8]


def valid_token_shape(raw: str) -> bool:
    return bool(_TOKEN_SHAPE.fullmatch(raw or ""))


def normalize_scopes(value: Any) -> list[str]:
    """Validate a requested scope list; raises 422 for an unknown scope."""
    if value is None:
        return default_scopes()
    if not isinstance(value, (list, tuple)) or not value:
        raise HTTPException(422, "scopes must be a non-empty list")
    wanted: list[str] = []
    for item in value:
        scope = str(item or "").strip()
        if scope not in SCOPES:
            raise HTTPException(422, f"unknown scope: {scope}")
        if scope not in wanted:
            wanted.append(scope)
    return wanted


def normalize_name(value: Any) -> str:
    name = str(value or "").strip()
    if not name or len(name) > NAME_MAX_CHARS or any(ord(char) < 32 for char in name):
        raise HTTPException(422, "name must be 1-60 printable characters")
    return name


def expiry_days(value: Any) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise HTTPException(422, "expires_in_days must be a whole number of days") from None
    if days < 1 or days > MAX_EXPIRY_DAYS:
        raise HTTPException(422, f"expires_in_days must be between 1 and {MAX_EXPIRY_DAYS}")
    return days


@dataclass(frozen=True)
class AgentIdentity:
    """Who is calling: the tenant, the token row and the scopes it carries."""

    tenant_id: str
    token_id: str
    name: str
    scopes: tuple[str, ...]

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes


def _tenant_id(value: str) -> str:
    return meta_channel.tenant_uuid(value)


def _json_row(sql: str) -> dict[str, Any] | None:
    raw = meta_channel.query(sql)
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    return row if isinstance(row, dict) else None


def _scopes_sql(scopes: list[str]) -> str:
    return "array[" + ",".join(meta_channel.literal(scope) for scope in scopes) + "]::text[]"


def _row_sql() -> str:
    return (
        "json_build_object("
        "'id',id,'name',name,'token_hint',token_hint,"
        "'scopes',to_jsonb(scopes),'created_at',created_at,"
        "'expires_at',expires_at,'revoked_at',revoked_at,'last_used_at',last_used_at"
        ")"
    )


def _public_row(row: dict[str, Any]) -> dict[str, Any]:
    scopes = row.get("scopes")
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "hint": row.get("token_hint"),
        "scopes": list(scopes) if isinstance(scopes, (list, tuple)) else [],
        "created_at": row.get("created_at"),
        "expires_at": row.get("expires_at"),
        "revoked_at": row.get("revoked_at"),
        "last_used_at": row.get("last_used_at"),
    }


def create(
    tenant_id: str,
    *,
    name: Any,
    scopes: Any = None,
    expires_in_days: Any = None,
    created_by: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Mint a token and return ``(plain_token, public_row)`` — the only reveal."""
    tid = _tenant_id(tenant_id)
    clean_name = normalize_name(name)
    granted = normalize_scopes(scopes)
    days = expiry_days(expires_in_days)
    raw = mint_token()
    expires_sql = f"now() + interval '{int(days)} days'" if days else "NULL"
    # uuid column: ``convert_from`` yields text, so the cast has to be explicit.
    created_by_sql = f"{meta_channel.literal(str(created_by))}::uuid" if created_by else "NULL"
    row = _json_row(
        "WITH inserted AS (INSERT INTO public.agent_tokens "
        "(tenant_id,name,token_hash,token_hint,scopes,created_by,expires_at) VALUES ("
        f"'{tid}',{meta_channel.literal(clean_name)},"
        f"{meta_channel.literal(hash_token(raw))},{meta_channel.literal(token_hint(raw))},"
        f"{_scopes_sql(granted)},{created_by_sql},{expires_sql}) RETURNING *) "
        f"SELECT {_row_sql()} FROM inserted"
    )
    if row is None:
        raise HTTPException(503, "agent token could not be created")
    return raw, _public_row(row)


def list_tokens(tenant_id: str) -> list[dict[str, Any]]:
    """Every token row for the owner's settings page (never the plain value)."""
    tid = _tenant_id(tenant_id)
    raw = meta_channel.query(
        "SELECT coalesce(jsonb_agg(" + _row_sql() + " ORDER BY created_at DESC),'[]'::jsonb) "
        f"FROM public.agent_tokens WHERE tenant_id='{tid}'"
    )
    rows = json.loads(raw) if raw else []
    return [_public_row(row) for row in rows if isinstance(row, dict)]


def revoke(tenant_id: str, token_id: str) -> dict[str, Any] | None:
    """Revoke one token; the next request with it is refused. Idempotent."""
    tid = _tenant_id(tenant_id)
    key = _tenant_id(token_id)
    row = _json_row(
        "WITH revoked AS (UPDATE public.agent_tokens "
        "SET revoked_at=coalesce(revoked_at, now()) "
        f"WHERE id='{key}' AND tenant_id='{tid}' RETURNING *) "
        f"SELECT {_row_sql()} FROM revoked"
    )
    return _public_row(row) if row is not None else None


def _expiry_passed(expires_at: Any) -> bool:
    text = str(expires_at or "").strip()
    if not text:
        return False
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return True  # an unreadable expiry fails closed
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp <= datetime.now(UTC)


def verify(raw: str) -> AgentIdentity | None:
    """Resolve a presented token to its tenant, or ``None`` when not valid.

    ``None`` covers every refusal: wrong shape, unknown hash, revoked, expired
    or a deleted tenant. A database failure raises :class:`HTTPException` 503 so
    an outage is never mistaken for a bad credential.
    """
    value = (raw or "").strip()
    if not valid_token_shape(value):
        return None
    row = _json_row(
        "SELECT coalesce(json_build_object("
        "'tenant_id',t.tenant_id,'token_id',t.id,'name',t.name,"
        "'scopes',to_jsonb(t.scopes),'expires_at',t.expires_at)::text,'null') "
        "FROM public.agent_tokens t JOIN public.tenants n ON n.id=t.tenant_id "
        f"WHERE t.token_hash={meta_channel.literal(hash_token(value))} "
        "AND t.revoked_at IS NULL AND n.status <> 'deleted' LIMIT 1"
    )
    if row is None or _expiry_passed(row.get("expires_at")):
        return None
    scopes = row.get("scopes")
    identity = AgentIdentity(
        tenant_id=meta_channel.tenant_uuid(str(row.get("tenant_id"))),
        token_id=str(row.get("token_id")),
        name=str(row.get("name") or ""),
        scopes=tuple(scopes) if isinstance(scopes, (list, tuple)) else (),
    )
    touch(identity)
    return identity


def touch(identity: AgentIdentity) -> None:
    """Best-effort ``last_used_at`` stamp, at most one write per minute."""
    try:
        meta_channel.query(
            "UPDATE public.agent_tokens SET last_used_at=now() "
            f"WHERE id='{_tenant_id(identity.token_id)}' AND (last_used_at IS NULL "
            "OR last_used_at < now() - interval '1 minute')"
        )
    except Exception:  # noqa: BLE001 - usage metadata is not worth failing a call
        log.warning("[mcp] last_used_at stamp failed")


# ---------------------------------------------------------------------------
# Per-token rate limit (sliding 60 s window, in-process)
# ---------------------------------------------------------------------------

_RATE_LOCK = threading.Lock()
_RATE_HITS: dict[str, list[float]] = {}
RATE_WINDOW_S = 60.0
DEFAULT_RATE_LIMIT = 60


def rate_limit() -> int:
    raw = os.environ.get("MCP_RATE_LIMIT_PER_MINUTE", "").strip()
    try:
        return max(1, int(raw)) if raw else DEFAULT_RATE_LIMIT
    except ValueError:
        return DEFAULT_RATE_LIMIT


def rate_limit_ok(token_id: str, *, limit: int | None = None) -> bool:
    """Record one hit for ``token_id``; ``False`` when the window is full."""
    cap = rate_limit() if limit is None else max(1, int(limit))
    now = time.monotonic()
    with _RATE_LOCK:
        hits = _RATE_HITS.setdefault(token_id, [])
        cutoff = now - RATE_WINDOW_S
        hits[:] = [hit for hit in hits if hit > cutoff]
        if len(hits) >= cap:
            return False
        hits.append(now)
        if len(_RATE_HITS) > 2000:  # bound memory for long-lived processes
            for stale in [key for key, window in _RATE_HITS.items() if not window][:500]:
                _RATE_HITS.pop(stale, None)
    return True


def reset_rate_limits() -> None:
    """Test helper: forget every recorded hit."""
    with _RATE_LOCK:
        _RATE_HITS.clear()


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


def record_call(tenant_id: str, token_id: str | None, tool: str, outcome: str) -> None:
    """Write one audit row (tenant, tool, actor token id, outcome).

    Never raises and never stores token material: an audit failure is logged and
    the caller continues, because a broken log must not break a setup step.
    """
    if outcome not in _OUTCOMES:
        return
    try:
        tid = meta_channel.tenant_uuid(str(tenant_id))
    except (ValueError, TypeError):
        return
    token_sql = "NULL"
    if token_id:
        try:
            token_sql = f"'{meta_channel.tenant_uuid(str(token_id))}'"
        except (ValueError, TypeError):
            token_sql = "NULL"
    safe_tool = re.sub(r"[^a-z_]", "", str(tool or ""))[:64] or "unknown_tool"
    try:
        meta_channel.query(
            "INSERT INTO public.agent_token_audit (tenant_id,token_id,tool,outcome) VALUES ("
            f"'{tid}',{token_sql},{meta_channel.literal(safe_tool)},"
            f"{meta_channel.literal(outcome)})"
        )
    except Exception:  # noqa: BLE001 - see docstring
        log.warning("[mcp-audit] could not record %s/%s", safe_tool, outcome)


__all__ = [
    "AgentIdentity",
    "DEFAULT_SCOPES",
    "MAX_EXPIRY_DAYS",
    "SCOPES",
    "TOKEN_PREFIX",
    "available_scopes",
    "create",
    "default_scopes",
    "expiry_days",
    "hash_token",
    "list_tokens",
    "mint_token",
    "normalize_name",
    "normalize_scopes",
    "rate_limit",
    "rate_limit_ok",
    "record_call",
    "reset_rate_limits",
    "revoke",
    "token_hint",
    "valid_token_shape",
    "verify",
]
