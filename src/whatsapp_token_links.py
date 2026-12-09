"""Single-use dashboard links where the user pastes the WhatsApp access token.

The WhatsApp access token must never be a tool argument: agent tool arguments
land in the agent's transcript and the provider's logs. Instead a tool returns
a URL; the owner opens it in the signed-in dashboard and pastes the System User
token there. The plain token travels only from the browser form to
``POST /api/integrations/whatsapp-token-link/complete`` and is written to
Postgres as Fernet ciphertext with ``META_TOKEN_ENCRYPTION_KEY`` — the same
scheme the BYO binding uses.

The link secret is carried in the URL *fragment* (``#...``), so it never
reaches an access log, a proxy or a ``Referer`` header. Only its SHA-256 hash is
stored.

Two uses:

* ``voicenow_bind_whatsapp`` stores the public Meta ids on the link, so
  submitting it completes the binding.
* ``voicenow_token_link`` has no ids yet: submitting stores the ciphertext for
  the tenant, and the next ``voicenow_bind_whatsapp`` call spends it.

A link is single-use (the first submit claims it atomically) and expires after
``MCP_TOKEN_LINK_TTL_MINUTES`` (15 by default).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from typing import Any

from fastapi import HTTPException

from src import meta_channel

LINK_PREFIX = "vnl_"
LINK_BYTES = 32
DEFAULT_TTL_MINUTES = 15
MAX_TTL_MINUTES = 120
# A submitted token that is waiting for the agent's next bind call outlives the
# link itself (the link is already spent at that point) but not forever.
PARKED_TTL_MINUTES = 1440

_PATH = "/connect/whatsapp-token"
_LINK_SHAPE = re.compile(r"^vnl_[A-Za-z0-9_-]{16,80}$")


def link_secret() -> str:
    """A fresh URL-fragment secret; never persisted by this helper."""
    return LINK_PREFIX + secrets.token_urlsafe(LINK_BYTES)


def link_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def valid_link_shape(secret: str) -> bool:
    return bool(_LINK_SHAPE.fullmatch(secret or ""))


def ttl_minutes() -> int:
    raw = os.environ.get("MCP_TOKEN_LINK_TTL_MINUTES", "").strip()
    try:
        value = int(raw) if raw else DEFAULT_TTL_MINUTES
    except ValueError:
        value = DEFAULT_TTL_MINUTES
    return max(1, min(value, MAX_TTL_MINUTES))


def link_url(origin: str, secret: str) -> str:
    """Dashboard URL for one link; the secret lives in the fragment."""
    return f"{origin.rstrip('/')}{_PATH}#{secret}"


def _json_row(sql: str) -> dict[str, Any] | None:
    raw = meta_channel.query(sql)
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    return row if isinstance(row, dict) else None


def _row_sql() -> str:
    return (
        "json_build_object("
        "'id',id,'app_id',app_id,'waba_id',waba_id,"
        "'phone_number_id',phone_number_id,'expires_at',expires_at,"
        "'used_at',used_at"
        ")"
    )


def _ids(value: str, field: str) -> str:
    text = str(value or "").strip()
    if not re.fullmatch(r"[0-9]{1,32}", text):
        raise HTTPException(422, f"invalid {field}")
    return text


def create(
    tenant_id: str,
    *,
    app_id: str | None = None,
    waba_id: str | None = None,
    phone_number_id: str | None = None,
    token_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Create one link; returns ``(secret, public_row)``.

    ``app_id``/``waba_id``/``phone_number_id`` are all-or-nothing: with ids the
    submit completes the binding, without them it only stores the token. Older
    unused links for the tenant expire at once so a user cannot paste into a
    stale tab.
    """
    tid = meta_channel.tenant_uuid(tenant_id)
    supplied = [value for value in (app_id, waba_id, phone_number_id) if str(value or "").strip()]
    if supplied and not all(str(value or "").strip() for value in (app_id, waba_id, phone_number_id)):
        raise HTTPException(422, "binding ids must be supplied together")
    if supplied:
        app = _ids(app_id, "app_id")
        waba = _ids(waba_id, "waba_id")
        phone = _ids(phone_number_id, "phone_number_id")
    else:
        app = waba = phone = ""
    token_sql = "NULL"
    if token_id:
        try:
            token_sql = f"'{meta_channel.tenant_uuid(str(token_id))}'"
        except (ValueError, TypeError):
            token_sql = "NULL"
    secret = link_secret()
    row = _json_row(
        "WITH expired AS (UPDATE public.whatsapp_token_links SET expires_at=now() "
        f"WHERE tenant_id='{tid}' AND used_at IS NULL AND expires_at > now() RETURNING 1), "
        "inserted AS (INSERT INTO public.whatsapp_token_links "
        "(tenant_id,link_hash,app_id,waba_id,phone_number_id,created_by_token,expires_at) "
        "VALUES ("
        f"'{tid}',{meta_channel.literal(link_hash(secret))},"
        f"{meta_channel.literal(app) if app else 'NULL'},"
        f"{meta_channel.literal(waba) if waba else 'NULL'},"
        f"{meta_channel.literal(phone) if phone else 'NULL'},"
        f"{token_sql},now() + interval '{int(ttl_minutes())} minutes') RETURNING *) "
        "SELECT " + _row_sql() + " FROM inserted"
    )
    if row is None:
        raise HTTPException(503, "WhatsApp token link could not be created")
    return secret, row


def claim(tenant_id: str, secret: str) -> dict[str, Any] | None:
    """Atomically spend a link. ``None`` for unknown, expired or used links."""
    tid = meta_channel.tenant_uuid(tenant_id)
    value = (secret or "").strip()
    if not valid_link_shape(value):
        return None
    return _json_row(
        "WITH claimed AS (UPDATE public.whatsapp_token_links "
        "SET used_at=now() "
        f"WHERE tenant_id='{tid}' AND link_hash={meta_channel.literal(link_hash(value))} "
        "AND used_at IS NULL AND expires_at > now() RETURNING *) "
        f"SELECT {_row_sql()} FROM claimed"
    )


def store_token(tenant_id: str, link_id: str, encrypted: str) -> None:
    """Attach the ciphertext of the pasted access token to a claimed link.

    The row's ``expires_at`` becomes the parked-token deadline: the link is
    already spent, so the only thing it still guards is how long the user (and
    their agent) has to bind before the ciphertext stops being usable.
    """
    tid = meta_channel.tenant_uuid(tenant_id)
    key = meta_channel.tenant_uuid(link_id)
    meta_channel.query(
        "UPDATE public.whatsapp_token_links SET encrypted_token="
        f"{meta_channel.literal(encrypted)}, "
        f"expires_at=now() + interval '{int(PARKED_TTL_MINUTES)} minutes' "
        f"WHERE id='{key}' AND tenant_id='{tid}'"
    )


def pending_token(tenant_id: str) -> str | None:
    """Decrypted access token parked by a submitted link, if any.

    Only the newest claimed link that carries ciphertext qualifies; the value is
    meant to be handed straight to :func:`meta_channel.save_byo_binding`.
    """
    tid = meta_channel.tenant_uuid(tenant_id)
    row = _json_row(
        "SELECT coalesce(json_build_object('id',id,'encrypted_token',encrypted_token)::text,'null') "
        "FROM public.whatsapp_token_links "
        f"WHERE tenant_id='{tid}' AND used_at IS NOT NULL AND encrypted_token IS NOT NULL "
        "AND expires_at > now() "
        "ORDER BY used_at DESC LIMIT 1"
    )
    if row is None:
        return None
    return meta_channel.decrypt_secret(str(row.get("encrypted_token") or ""))


def consume_pending(tenant_id: str) -> None:
    """Forget parked ciphertext once the token has reached the vault."""
    tid = meta_channel.tenant_uuid(tenant_id)
    meta_channel.query(
        "UPDATE public.whatsapp_token_links SET encrypted_token=NULL "
        f"WHERE tenant_id='{tid}' AND used_at IS NOT NULL AND encrypted_token IS NOT NULL"
    )


def release(tenant_id: str, link_id: str) -> None:
    """Return a claimed link to the unused state after a failed submit."""
    tid = meta_channel.tenant_uuid(tenant_id)
    key = meta_channel.tenant_uuid(link_id)
    try:
        meta_channel.query(
            "UPDATE public.whatsapp_token_links SET used_at=NULL, encrypted_token=NULL "
            f"WHERE id='{key}' AND tenant_id='{tid}' AND used_at IS NOT NULL"
        )
    except Exception:  # noqa: BLE001 - the link stays spent; a new one is cheap
        pass


__all__ = [
    "DEFAULT_TTL_MINUTES",
    "LINK_PREFIX",
    "MAX_TTL_MINUTES",
    "PARKED_TTL_MINUTES",
    "claim",
    "consume_pending",
    "create",
    "link_hash",
    "link_secret",
    "link_url",
    "pending_token",
    "release",
    "store_token",
    "ttl_minutes",
    "valid_link_shape",
]
