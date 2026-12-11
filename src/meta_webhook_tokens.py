"""Per-tenant WhatsApp webhook verify token.

Meta only asks for a verify token during the webhook ``GET`` handshake. The
operator env value (``META_WEBHOOK_VERIFY_TOKEN``) was the only source until
now, so a self-hoster could not hand the value to their own AI agent. Each
tenant now gets a random, URL-safe token that the owner can read (and rotate)
in the dashboard; the env value keeps working as an operator fallback.

The token is **not** a signature secret: every ``POST /api/meta/webhook`` still
has to pass ``X-Hub-Signature-256`` with ``META_APP_SECRET``. Storing it in
clear text is what makes it revealable, and the only thing it unlocks is the
handshake that proves control of the callback URL.

Rotation is an upsert, so the previous token stops matching immediately.

``public.meta_webhook_tokens`` (``migrations/0008``):

* ``tenant_id``  — one token per tenant, cascades with the tenant;
* ``token``      — the URL-safe value the owner copies into Meta;
* ``created_at`` — first generation;
* ``rotated_at`` — last generation or rotation.
"""

from __future__ import annotations

import json
import re
import secrets
from typing import Any

from fastapi import HTTPException

from src import meta_channel

# 24 random bytes -> 32 url-safe characters, no padding.
TOKEN_BYTES = 24
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,128}$")


def new_verify_token() -> str:
    """Return a fresh URL-safe verify token (never persisted by this helper)."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def valid_token_shape(value: str) -> bool:
    """True for the URL-safe shape we generate (also accepted for lookup)."""
    return bool(TOKEN_PATTERN.fullmatch(value or ""))


def _tenant_id(tenant_id: str) -> str:
    return meta_channel.tenant_uuid(tenant_id)


def _json_row(sql: str) -> dict[str, Any] | None:
    raw = meta_channel.query(sql)
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    return row if isinstance(row, dict) else None


def _object_sql() -> str:
    return (
        "coalesce(json_build_object("
        "'token',token,"
        "'created_at',created_at,"
        "'rotated_at',rotated_at"
        ")::text,'null')"
    )


def current(tenant_id: str) -> dict[str, Any] | None:
    """Return this tenant's token metadata, or ``None`` when none exists yet."""
    tid = _tenant_id(tenant_id)
    return _json_row(
        f"SELECT {_object_sql()} FROM public.meta_webhook_tokens WHERE tenant_id='{tid}'"
    )


def provision(tenant_id: str) -> dict[str, Any]:
    """Return the tenant token, generating one on first use.

    The upsert returns the existing row unchanged when one is already present,
    so two dashboard tabs opening at once cannot race a tenant into two
    tokens.
    """
    entry = current(tenant_id)
    if entry is not None:
        return entry
    tid = _tenant_id(tenant_id)
    token = new_verify_token()
    row = _json_row(
        "WITH upserted AS ("
        "INSERT INTO public.meta_webhook_tokens AS t (tenant_id,token) "
        f"VALUES ('{tid}',{meta_channel.literal(token)}) "
        "ON CONFLICT (tenant_id) DO UPDATE SET token=t.token "
        f"RETURNING t.token,t.created_at,t.rotated_at) SELECT {_object_sql()} FROM upserted"
    )
    if row is None:
        # The only way to lose the race is a concurrent writer that committed
        # between the SELECT and the INSERT; read it back.
        entry = current(tenant_id)
        if entry is None:
            raise HTTPException(503, "webhook token unavailable")
        return entry
    return row


def rotate(tenant_id: str) -> dict[str, Any]:
    """Replace the tenant token; the previous value stops matching at once."""
    tid = _tenant_id(tenant_id)
    token = new_verify_token()
    row = _json_row(
        "WITH upserted AS ("
        "INSERT INTO public.meta_webhook_tokens AS t (tenant_id,token) "
        f"VALUES ('{tid}',{meta_channel.literal(token)}) "
        "ON CONFLICT (tenant_id) DO UPDATE "
        "SET token=excluded.token, rotated_at=now() "
        f"RETURNING t.token,t.created_at,t.rotated_at) SELECT {_object_sql()} FROM upserted"
    )
    if row is None:
        raise HTTPException(503, "webhook token unavailable")
    return row


def tenant_for_token(raw: str) -> str | None:
    """Resolve a presented token to its tenant, or ``None`` when unknown.

    Only our URL-safe shape is queried; the operator env token is compared
    separately and never reaches this lookup.
    """
    value = (raw or "").strip()
    if not valid_token_shape(value):
        return None
    tid = meta_channel.query(
        "SELECT tenant_id FROM public.meta_webhook_tokens "
        f"WHERE token={meta_channel.literal(value)} LIMIT 1"
    )
    value = (tid or "").strip()
    if not value:
        return None
    try:
        return meta_channel.tenant_uuid(value)
    except ValueError:
        return None


__all__ = [
    "TOKEN_BYTES",
    "current",
    "new_verify_token",
    "provision",
    "rotate",
    "tenant_for_token",
    "valid_token_shape",
]
