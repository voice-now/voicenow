"""Encrypted binding store for manual Meta-social channels (Messenger & Instagram DM).

The WhatsApp vault lives in ``public.meta_channels``; social channels reuse the
existing ``public.channel_bindings`` registry with additive credential columns
(``migrations/0017_messenger_social_channels.sql`` and the additive
``page_id`` column from ``0018_instagram_dm_page_link.sql``). Tokens are
encrypted with the same Fernet helper (``META_TOKEN_ENCRYPTION_KEY``) and are
never returned outside :func:`channel_credentials`.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from src import meta_channel, meta_webhook_tokens
from src.channels.meta_social import SOCIAL_CHANNELS
from src.meta_graph_setup.config import is_valid_access_token

_ASSET_RE = re.compile(r"[0-9]{1,32}")
_APP_ID_RE = re.compile(r"[0-9]{1,32}")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _channel(channel: str) -> str:
    kind = str(channel or "").strip().lower()
    if kind not in SOCIAL_CHANNELS:
        raise HTTPException(422, "unsupported social channel")
    return kind


def _asset(value: Any, channel: str) -> str:
    text = str(value or "").strip()
    if not _ASSET_RE.fullmatch(text):
        field = "page_id" if channel == "messenger" else "ig_id"
        raise HTTPException(422, f"invalid {field}")
    return text


def _linked_page(value: Any) -> str:
    text = str(value or "").strip()
    if not _ASSET_RE.fullmatch(text):
        raise HTTPException(422, "invalid page_id")
    return text


def _verify_token(value: Any) -> str:
    if not isinstance(value, str):
        raise HTTPException(422, "invalid verify_token")
    token = value.strip()
    if not token or len(token) > 256 or _CONTROL_RE.search(token):
        raise HTTPException(422, "invalid verify_token")
    if not meta_webhook_tokens.valid_token_shape(token):
        raise HTTPException(422, "invalid verify_token")
    return token


def _register_handshake_token(tenant_id: str, token: str) -> None:
    """Make an explicit verify token match the shared webhook GET handshake."""
    tid = meta_channel.tenant_uuid(tenant_id)
    meta_channel.query(
        "INSERT INTO public.meta_webhook_tokens AS t (tenant_id,token) "
        f"VALUES ('{tid}',{meta_channel.literal(token)}) "
        "ON CONFLICT (tenant_id) DO UPDATE "
        "SET token=excluded.token, rotated_at=now()"
    )


def _row_scopes(value: Any) -> list[str]:
    """Normalize the stored ``granted_scopes`` json into a sorted string list."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if not isinstance(value, (list, tuple)):
        return []
    scopes = {
        item.strip()
        for item in value
        if isinstance(item, str) and item.strip()
    }
    return sorted(scopes)


def _clean_label(value: Any, field: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 256:
        raise HTTPException(422, f"invalid {field}")
    cleaned = "".join(
        " " if ord(char) < 32 or ord(char) == 127 else char for char in value
    )
    cleaned = " ".join(cleaned.split())
    return cleaned[:limit] if cleaned else None


def _expiry_iso(value: Any) -> str | None:
    """Validate an optional ISO-8601 expiry and normalize it to UTC ``Z``."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str) or len(value) > 64:
        raise HTTPException(422, "invalid token_expires_at")
    text = value.strip()
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "invalid token_expires_at") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (
        moment.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _granted_scopes(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or len(value) > 64:
        raise HTTPException(422, "invalid granted_scopes")
    scopes: set[str] = set()
    for item in value:
        if (
            not isinstance(item, str)
            or not item.strip()
            or len(item) > 128
            or _CONTROL_RE.search(item)
            or any(char.isspace() for char in item.strip())
        ):
            raise HTTPException(422, "invalid granted_scopes")
        scopes.add(item.strip())
    return sorted(scopes)


def _row(tenant_id: str, channel: str) -> dict[str, Any] | None:
    tid = meta_channel.tenant_uuid(tenant_id)
    raw = meta_channel.query(
        "SELECT coalesce(json_build_object("
        "'channel',channel,'external_id',external_id,'display_name',display_name,"
        "'status',status,'verify_token',to_jsonb(channel_bindings)->>'verify_token',"
        "'app_id',to_jsonb(channel_bindings)->>'app_id',"
        "'page_id',to_jsonb(channel_bindings)->>'page_id',"
        "'verified_at',to_jsonb(channel_bindings)->>'verified_at',"
        "'source',credentials_ref,"
        "'token_kind',to_jsonb(channel_bindings)->>'token_kind',"
        "'token_expires_at',to_jsonb(channel_bindings)->>'token_expires_at',"
        "'granted_scopes',to_jsonb(channel_bindings)->'granted_scopes',"
        "'onboarding_source',to_jsonb(channel_bindings)->>'onboarding_source',"
        "'asset_name',to_jsonb(channel_bindings)->>'asset_name',"
        "'asset_handle',to_jsonb(channel_bindings)->>'asset_handle'"
        ")::text,'null') "
        f"FROM public.channel_bindings WHERE tenant_id='{tid}' "
        f"AND channel={meta_channel.literal(channel)} "
        "ORDER BY updated_at DESC LIMIT 1"
    )
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    return row if isinstance(row, dict) and row.get("external_id") else None


def public_status(tenant_id: str, channel: str = "messenger") -> dict[str, Any]:
    """Owner-visible binding state without the access token."""
    kind = _channel(channel)
    row = _row(tenant_id, kind)
    credentials_ready = meta_channel.credential_storage_ready()
    if row is None:
        payload: dict[str, Any] = {
            "connected": False,
            "channel": kind,
            "page_id": None,
            "asset_id": None,
            "display_name": None,
            "verify_token": None,
            "app_id": None,
            "status": None,
            "verified": False,
            "verified_at": None,
            "source": None,
            "token_kind": None,
            "token_expires_at": None,
            "granted_scopes": [],
            "onboarding_source": None,
            "asset_name": None,
            "asset_handle": None,
            "credentials_ready": credentials_ready,
            "readiness": "channel_unbound",
        }
        if kind == "instagram":
            payload["ig_id"] = None
            payload["instagram_user_id"] = None
        return payload
    asset_id = str(row.get("external_id") or "")
    verified = str(row.get("status") or "") == "active"
    if not credentials_ready:
        readiness = "credential_storage_unavailable"
    elif verified:
        readiness = "ready"
    else:
        readiness = "verification_required"
    payload: dict[str, Any] = {
        "connected": True,
        "channel": kind,
        "page_id": asset_id if kind == "messenger" else row.get("page_id"),
        "asset_id": asset_id,
        "display_name": row.get("display_name"),
        "verify_token": row.get("verify_token"),
        "app_id": row.get("app_id"),
        "status": row.get("status"),
        "verified": verified,
        "verified_at": row.get("verified_at"),
        "source": row.get("source"),
        "token_kind": row.get("token_kind"),
        "token_expires_at": row.get("token_expires_at"),
        "granted_scopes": _row_scopes(row.get("granted_scopes")),
        "onboarding_source": row.get("onboarding_source"),
        "asset_name": row.get("asset_name"),
        "asset_handle": row.get("asset_handle"),
        "credentials_ready": credentials_ready,
        "readiness": readiness,
    }
    if kind == "instagram":
        payload["ig_id"] = asset_id
        payload["instagram_user_id"] = asset_id
    return payload


def binding_for_tenant(tenant_id: str, channel: str = "messenger") -> dict[str, Any] | None:
    """Adapter-ready binding without the encrypted token."""
    kind = _channel(channel)
    row = _row(tenant_id, kind)
    if row is None:
        return None
    asset_id = str(row.get("external_id") or "")
    return {
        "tenant_id": meta_channel.tenant_uuid(tenant_id),
        "channel": kind,
        "external_id": asset_id,
        "asset_id": asset_id,
        "page_id": asset_id if kind == "messenger" else row.get("page_id"),
        "display_name": row.get("display_name"),
        "verify_token": row.get("verify_token"),
        "app_id": row.get("app_id"),
        "status": row.get("status"),
        "source": row.get("source"),
        "token_kind": row.get("token_kind"),
        "token_expires_at": row.get("token_expires_at"),
        "granted_scopes": _row_scopes(row.get("granted_scopes")),
        "onboarding_source": row.get("onboarding_source"),
        "asset_name": row.get("asset_name"),
        "asset_handle": row.get("asset_handle"),
        **(
            {"ig_id": asset_id, "instagram_user_id": asset_id}
            if kind == "instagram"
            else {}
        ),
    }


def channel_credentials(tenant_id: str, channel: str = "messenger") -> tuple[str, str]:
    """Return ``(asset_id, decrypted_access_token)``; caller must not log it."""
    kind = _channel(channel)
    tid = meta_channel.tenant_uuid(tenant_id)
    raw = meta_channel.query(
        "SELECT coalesce(json_build_array("
        "external_id,to_jsonb(channel_bindings)->>'encrypted_token'"
        ")::text,'null') "
        f"FROM public.channel_bindings WHERE tenant_id='{tid}' "
        f"AND channel={meta_channel.literal(kind)} "
        "ORDER BY updated_at DESC LIMIT 1"
    )
    if not raw or raw == "null":
        raise HTTPException(404, f"{kind} channel unavailable")
    asset_id, encrypted = json.loads(raw)
    if not asset_id or not encrypted:
        raise HTTPException(503, f"{kind} credential unavailable")
    try:
        token = meta_channel.decrypt_secret(str(encrypted))
    except Exception as exc:  # noqa: BLE001 — never leak ciphertext/key details
        raise HTTPException(503, f"{kind} credential unavailable") from exc
    return str(asset_id), token


def _provision_verify_token(tenant_id: str) -> str:
    entry = meta_webhook_tokens.provision(tenant_id)
    token = entry.get("token") if isinstance(entry, dict) else None
    if not token:
        raise HTTPException(503, "webhook verify token unavailable")
    return str(token)


def save_binding(
    tenant_id: str,
    *,
    channel: str = "messenger",
    asset_id: Any,
    access_token: Any,
    page_id: Any = None,
    verify_token: Any = None,
    display_name: Any = None,
    app_id: Any = None,
    source: str = "manual",
) -> dict[str, Any]:
    """Validate, encrypt and upsert one manual social channel binding.

    A saved binding starts ``pending`` (never connected). Verification promotes
    it only after the live Graph checks and webhook readiness pass.
    """
    kind = _channel(channel)
    asset = _asset(asset_id, kind)
    linked_page = _linked_page(page_id) if kind == "instagram" else None
    token = access_token.strip() if isinstance(access_token, str) else ""
    if not token or len(token) > 4096 or not is_valid_access_token(token):
        raise HTTPException(422, "invalid access_token")
    if verify_token is None:
        verify = _provision_verify_token(tenant_id)
        explicit_verify = False
    else:
        verify = _verify_token(verify_token)
        explicit_verify = True
    name = None
    if display_name is not None:
        if not isinstance(display_name, str) or len(display_name) > 200:
            raise HTTPException(422, "invalid display_name")
        name = display_name.strip() or None
    app = None
    if app_id not in (None, ""):
        app = str(app_id).strip()
        if not _APP_ID_RE.fullmatch(app):
            raise HTTPException(422, "invalid app_id")
    source = str(source or "manual")[:32]
    tid = meta_channel.tenant_uuid(tenant_id)
    encrypted = meta_channel.encrypt_secret(token)
    # Conflict-first: a foreign owner must be refused before the caller's
    # previous binding is touched (and before any verify-token rotation).
    existing_owner = meta_channel.query(
        "SELECT tenant_id FROM public.channel_bindings "
        f"WHERE channel={meta_channel.literal(kind)} "
        f"AND external_id={meta_channel.literal(asset)} LIMIT 1"
    ).strip()
    if existing_owner and existing_owner.lower() != tid:
        label = "page" if kind == "messenger" else "account"
        raise HTTPException(409, f"{label} already bound to another business")
    if explicit_verify:
        _register_handshake_token(tid, verify)
    # One asset per tenant and channel for the MVP; removing the old row first
    # keeps the (tenant, channel) lookup deterministic.
    meta_channel.query(
        "DELETE FROM public.channel_bindings "
        f"WHERE tenant_id='{tid}' AND channel={meta_channel.literal(kind)} "
        f"AND external_id<>{meta_channel.literal(asset)}"
    )
    app_value = meta_channel.literal(app) if app else "NULL"
    page_value = meta_channel.literal(linked_page) if linked_page else "NULL"
    result = meta_channel.query(
        f"""INSERT INTO public.channel_bindings AS b
        (tenant_id,channel,external_id,display_name,mode,status,capabilities,
         credentials_ref,encrypted_token,verify_token,app_id,page_id,verified_at)
        VALUES ('{tid}',{meta_channel.literal(kind)},{meta_channel.literal(asset)},
                {meta_channel.literal(name)},'standard','pending',
                '{{"voice": false, "messaging": true}}'::jsonb,{meta_channel.literal(source)},
                {meta_channel.literal(encrypted)},{meta_channel.literal(verify)},
                {app_value},{page_value},NULL)
        ON CONFLICT (channel,external_id) DO UPDATE SET
          tenant_id=excluded.tenant_id,
          display_name=coalesce(excluded.display_name, b.display_name),
          mode='standard',
          status='pending',
          capabilities=excluded.capabilities,
          credentials_ref=excluded.credentials_ref,
          encrypted_token=excluded.encrypted_token,
          verify_token=coalesce(excluded.verify_token, b.verify_token),
          app_id=coalesce(excluded.app_id, b.app_id),
          page_id=coalesce(excluded.page_id, b.page_id),
          verified_at=NULL,
          updated_at=now()
        WHERE b.tenant_id = excluded.tenant_id
        RETURNING tenant_id"""
    )
    if not (result or "").strip():
        quoted_tid = "'" + tid + "'"
        conflict = meta_channel.query(
            "SELECT 1 FROM public.channel_bindings "
            f"WHERE channel={meta_channel.literal(kind)} "
            f"AND external_id={meta_channel.literal(asset)} "
            f"AND tenant_id<>{quoted_tid}"
        )
        if (conflict or "").strip():
            label = "page" if kind == "messenger" else "account"
            raise HTTPException(409, f"{label} already bound to another business")
        raise HTTPException(409, f"{kind} binding not saved")
    return public_status(tenant_id, kind)


def mark_binding_verified(
    tenant_id: str,
    *,
    verified: bool,
    channel: str = "messenger",
    display_name: str | None = None,
) -> None:
    """Promote to ``active`` only after verification; otherwise return to pending."""
    kind = _channel(channel)
    tid = meta_channel.tenant_uuid(tenant_id)
    sets = (
        ["status='active'", "verified_at=now()"]
        if verified
        else ["status='pending'", "verified_at=NULL"]
    )
    if isinstance(display_name, str) and display_name.strip():
        sets.append(f"display_name={meta_channel.literal(display_name.strip()[:200])}")
    sets.append("updated_at=now()")
    meta_channel.query(
        "UPDATE public.channel_bindings SET "
        + ", ".join(sets)
        + f" WHERE tenant_id='{tid}' AND channel={meta_channel.literal(kind)}"
    )


def ensure_verify_token(tenant_id: str, channel: str = "messenger") -> str | None:
    """Return the stored handshake token, provisioning and persisting if absent."""
    kind = _channel(channel)
    row = _row(tenant_id, kind)
    stored = str((row or {}).get("verify_token") or "").strip()
    if stored:
        return stored
    token = _provision_verify_token(tenant_id)
    if row is not None:
        tid = meta_channel.tenant_uuid(tenant_id)
        meta_channel.query(
            "UPDATE public.channel_bindings SET "
            f"verify_token={meta_channel.literal(token)}, updated_at=now() "
            f"WHERE tenant_id='{tid}' AND channel={meta_channel.literal(kind)}"
        )
    return token


def stored_verify_token(tenant_id: str, channel: str = "messenger") -> str | None:
    """Read the per-tenant handshake token without mutating or provisioning."""
    kind = _channel(channel)
    row = _row(tenant_id, kind)
    stored = str((row or {}).get("verify_token") or "").strip()
    if stored:
        return stored
    try:
        entry = meta_webhook_tokens.current(tenant_id)
    except Exception:  # noqa: BLE001 — redaction fallback must never fail a send
        return None
    token = entry.get("token") if isinstance(entry, dict) else None
    return str(token).strip() if token else None


def tenant_for_asset(channel: str, asset_id: Any) -> str | None:
    """Resolve an inbound webhook Page/IG asset to its tenant."""
    try:
        kind = _channel(channel)
    except HTTPException:
        return None
    asset = str(asset_id or "").strip()
    if not _ASSET_RE.fullmatch(asset):
        return None
    try:
        raw = meta_channel.query(
            "SELECT tenant_id FROM public.channel_bindings "
            f"WHERE channel={meta_channel.literal(kind)} "
            f"AND external_id={meta_channel.literal(asset)} LIMIT 1"
        )
        value = (raw or "").strip()
        return meta_channel.tenant_uuid(value) if value else None
    except Exception:  # noqa: BLE001 — an unknown asset is simply not routed
        return None


def save_hub_binding(
    tenant_id: str,
    *,
    channel: str,
    asset_id: Any,
    access_token: Any,
    parent_asset_id: Any = None,
    token_expires_at: Any = None,
    granted_scopes: Any = None,
    onboarding_source: Any = "tech_provider",
    token_kind: Any = "page",
    asset_name: Any = None,
    asset_handle: Any = None,
    app_id: Any = None,
) -> dict[str, Any]:
    """Persist one Hub-bound social credential atomically.

    The Hub has already verified the token, Page subscription and asset
    ownership before calling ``hub-bind``. This function validates the envelope
    shape again, enforces conflict-first ownership across tenants (409 with no
    mutation to an incumbent tenant) and writes the encrypted token, expiry and
    metadata in one statement. Re-binding by the same tenant updates the token
    and reactivates the binding.
    """
    from src import meta_hub

    if not meta_hub.hub_configured():
        raise HTTPException(409, "Meta Hub forwarding is not configured")
    kind = _channel(channel)
    asset = _asset(asset_id, kind)
    if kind == "instagram":
        linked_page = _linked_page(parent_asset_id)
    else:
        linked_page = None
        if parent_asset_id not in (None, ""):
            linked_page = _linked_page(parent_asset_id)
            if linked_page != asset:
                raise HTTPException(422, "invalid page_id")
    token = access_token.strip() if isinstance(access_token, str) else ""
    if not token or len(token) > 4096 or not is_valid_access_token(token):
        raise HTTPException(422, "invalid access_token")
    expiry = _expiry_iso(token_expires_at)
    scopes = _granted_scopes(granted_scopes)
    source = str(onboarding_source or "").strip()
    if source not in ("hub", "tech_provider"):
        raise HTTPException(422, "invalid onboarding_source")
    kind_token = str(token_kind or "").strip()
    if kind_token != "page":
        raise HTTPException(422, "invalid token_kind")
    name = _clean_label(asset_name, "asset_name", 128)
    handle = _clean_label(asset_handle, "asset_handle", 64)
    display_name = name or handle
    app = None
    if app_id not in (None, ""):
        app = str(app_id).strip()
        if not _APP_ID_RE.fullmatch(app):
            raise HTTPException(422, "invalid app_id")
    tid = meta_channel.tenant_uuid(tenant_id)
    encrypted = meta_channel.encrypt_secret(token)
    # Conflict-first: never touch (or delete) anything before proving the
    # (channel, asset) key is not owned by another tenant.
    existing_owner = meta_channel.query(
        "SELECT tenant_id FROM public.channel_bindings "
        f"WHERE channel={meta_channel.literal(kind)} "
        f"AND external_id={meta_channel.literal(asset)} LIMIT 1"
    ).strip()
    if existing_owner and existing_owner.lower() != tid:
        label = "page" if kind == "messenger" else "account"
        raise HTTPException(409, f"{label} already bound to another business")
    app_value = meta_channel.literal(app) if app else "NULL"
    page_value = meta_channel.literal(linked_page) if linked_page else "NULL"
    expiry_value = (
        f"{meta_channel.literal(expiry)}::timestamptz" if expiry else "NULL"
    )
    scopes_value = (
        f"{meta_channel.literal(json.dumps(scopes))}::jsonb" if scopes else "'[]'::jsonb"
    )
    result = meta_channel.query(
        f"""WITH removed AS (
          DELETE FROM public.channel_bindings
          WHERE tenant_id='{tid}' AND channel={meta_channel.literal(kind)}
            AND external_id<>{meta_channel.literal(asset)}
        )
        INSERT INTO public.channel_bindings AS b
        (tenant_id,channel,external_id,display_name,mode,status,capabilities,
         credentials_ref,encrypted_token,verify_token,app_id,page_id,verified_at,
         token_kind,token_expires_at,granted_scopes,onboarding_source,
         asset_name,asset_handle)
        VALUES ('{tid}',{meta_channel.literal(kind)},{meta_channel.literal(asset)},
                {meta_channel.literal(display_name)},'standard','active',
                '{{"voice": false, "messaging": true}}'::jsonb,'hub',
                {meta_channel.literal(encrypted)},NULL,
                {app_value},{page_value},now(),
                {meta_channel.literal(kind_token)},{expiry_value},{scopes_value},
                {meta_channel.literal(source)},
                {meta_channel.literal(name)},{meta_channel.literal(handle)})
        ON CONFLICT (channel,external_id) DO UPDATE SET
          tenant_id=excluded.tenant_id,
          display_name=excluded.display_name,
          mode='standard',
          status='active',
          capabilities=excluded.capabilities,
          credentials_ref='hub',
          encrypted_token=excluded.encrypted_token,
          verify_token=coalesce(b.verify_token, excluded.verify_token),
          app_id=coalesce(excluded.app_id, b.app_id),
          page_id=excluded.page_id,
          verified_at=now(),
          token_kind=excluded.token_kind,
          token_expires_at=excluded.token_expires_at,
          granted_scopes=excluded.granted_scopes,
          onboarding_source=excluded.onboarding_source,
          asset_name=excluded.asset_name,
          asset_handle=excluded.asset_handle,
          updated_at=now()
        WHERE b.tenant_id = excluded.tenant_id
        RETURNING tenant_id"""
    )
    if not (result or "").strip():
        quoted_tid = "'" + tid + "'"
        conflict = meta_channel.query(
            "SELECT 1 FROM public.channel_bindings "
            f"WHERE channel={meta_channel.literal(kind)} "
            f"AND external_id={meta_channel.literal(asset)} "
            f"AND tenant_id<>{quoted_tid}"
        )
        if (conflict or "").strip():
            label = "page" if kind == "messenger" else "account"
            raise HTTPException(409, f"{label} already bound to another business")
        raise HTTPException(409, f"{kind} binding not saved")
    return public_status(tenant_id, kind)


def delete_binding(
    tenant_id: str,
    *,
    channel: str,
    asset_id: Any = None,
) -> bool:
    """Delete one social binding for this tenant only (never other channels)."""
    kind = _channel(channel)
    tid = meta_channel.tenant_uuid(tenant_id)
    scope = f"WHERE tenant_id='{tid}' AND channel={meta_channel.literal(kind)}"
    if asset_id not in (None, ""):
        scope += f" AND external_id={meta_channel.literal(_asset(asset_id, kind))}"
    raw = meta_channel.query(
        "DELETE FROM public.channel_bindings " + scope + " RETURNING tenant_id"
    )
    return bool((raw or "").strip())


__all__ = [
    "binding_for_tenant",
    "channel_credentials",
    "delete_binding",
    "ensure_verify_token",
    "mark_binding_verified",
    "public_status",
    "save_binding",
    "save_hub_binding",
    "stored_verify_token",
    "tenant_for_asset",
]
