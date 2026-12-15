"""Binding kanal resmi Meta (100% official) — vault kredensial + registri binding D-24.

Sejak D-24 tidak ada lagi jalur QR/WhatsApp Web: tidak ada `writer`, tidak ada
`qr_seen_at`, tidak ada transisi drain/promote. Satu nomor resmi per tenant,
token disimpan terenkripsi (Fernet, ``META_TOKEN_ENCRYPTION_KEY``) dan **tidak
pernah** dikembalikan ke pemanggil selain lewat :func:`channel_credentials`
(untuk adapter yang langsung memanggil Graph API).

Dua tabel dipakai:

* ``public.meta_channels`` — vault kredensial terenkripsi (dipakai modul ini).
* ``public.channel_bindings`` — registri binding publik D-24 (kana, external_id,
  mode, status, capabilities). Ditulis *best-effort* supaya laporan/UI punya
  sumber D-24 tanpa membuat onboarding gagal bila migrasi belum mendarat.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from src.control_plane import db

MODES = ("standard", "coexistence")

# Capability minimum yang harus dibuktikan bukti signup sebelum kanal boleh aktif.
REQUIRED_PERMISSIONS = ("whatsapp_business_management", "whatsapp_business_messaging")


def meta_enabled() -> bool:
    """Tech Provider sudah disetujui → Managed Cloud onboarding resmi boleh jalan."""
    return os.environ.get("META_TECH_PROVIDER_APPROVED") == "1"


def byo_enabled() -> bool:
    """Self-hosted BYO Meta app onboarding.

    The open-source deployment does not need Meta Tech Provider approval: the
    operator owns the Meta app, WABA and System User token. This stays enabled
    by default and can be switched off explicitly with ``META_BYO_ENABLED=0``
    for managed deployments that only allow the Tech Provider flow.
    """
    value = os.environ.get("META_BYO_ENABLED", "1").strip().lower()
    return value not in ("0", "false", "no", "off")


def coexistence_enabled() -> bool:
    """Mode Coexistence hanya dibuka bila Meta mengizinkan (config id khusus)."""
    return os.environ.get("META_COEXISTENCE_ENABLED") == "1"


def literal(value: str | None) -> str:
    # psql dipanggil dengan -c; hex membuat input bebas dari escaping SQL,
    # client_encoding, dan standard_conforming_strings. ``None`` = SQL NULL.
    if value is None:
        return "NULL"
    return f"convert_from(decode('{str(value).encode().hex()}','hex'),'UTF8')"


def tenant_uuid(value: str) -> str:
    return str(UUID(str(value)))


def query(sql: str) -> str:
    try:
        return db.psql_service(sql)
    except db.DatabaseError as exc:
        raise HTTPException(503, "official channel store unavailable") from exc


def _cipher() -> Fernet:
    """Fernet cipher for access tokens, with an actionable configuration error."""
    key = os.environ.get("META_TOKEN_ENCRYPTION_KEY", "").strip()
    if not key:
        raise HTTPException(
            503,
            "META_TOKEN_ENCRYPTION_KEY is not set; cannot store Meta credentials securely",
        )
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            503,
            "META_TOKEN_ENCRYPTION_KEY is invalid; expected a 32-byte url-safe Base64 Fernet key",
        ) from exc


def credential_storage_ready() -> bool:
    """True bila kunci enkripsi kredensial tersedia dan valid."""
    try:
        _cipher()
        return True
    except HTTPException:
        return False


def encrypt_secret(value: str) -> str:
    """Fernet-encrypt one secret with ``META_TOKEN_ENCRYPTION_KEY``.

    The single encryption scheme for Meta credentials. Callers that need a
    holding place before a full binding exists (the dashboard one-time token
    link) store this ciphertext and decrypt it with :func:`decrypt_secret`; the
    plain value never reaches the database, a log or a response.
    """
    return _cipher().encrypt(str(value).encode("utf-8")).decode("ascii")


def decrypt_secret(value: str) -> str:
    """Decrypt a value produced by :func:`encrypt_secret`."""
    try:
        return _cipher().decrypt(str(value).encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise HTTPException(503, "stored Meta credential could not be read") from exc


def _mode_of(alias: str) -> str:
    # Whole-row json reads NULL when the coexistence migration has not landed
    # yet, so callers keep working against the previous schema.
    return f"coalesce(to_jsonb({alias})->>'onboarding_mode','standard')"


def public_status(tenant_id: str) -> dict[str, Any]:
    """Status kanal resmi untuk owner & UI (tanpa token, tanpa state QR)."""
    tid = tenant_uuid(tenant_id)
    result = query(
        f"""SELECT json_build_object('connected',true,
        'phone_suffix',right(phone_number_id,4),
        'phone_number_id',phone_number_id,
        'waba_id',waba_id,
        'app_id',to_jsonb(meta_channels)->>'app_id',
        'source',to_jsonb(meta_channels)->>'onboarding_source',
        'onboarding_mode',to_jsonb(meta_channels)->>'onboarding_mode',
        'active',(SELECT coalesce(bool_or(b.status='active'),false) FROM public.channel_bindings b
                  WHERE b.tenant_id=meta_channels.tenant_id AND b.channel='whatsapp'),
        'reconnect_required',EXISTS (SELECT 1 FROM public.meta_channel_events e
           WHERE e.tenant_id=meta_channels.tenant_id AND e.kind='sync'
             AND e.payload->>'event' IN ('PARTNER_REMOVED','ACCOUNT_OFFBOARDED')
             AND e.created_at > meta_channels.updated_at)) FROM public.meta_channels
        WHERE tenant_id='{tid}'"""
    )
    row = (
        json.loads(result)
        if result
        else {"connected": False, "reconnect_required": False}
    )
    mode = row.pop("onboarding_mode", None)
    mode = (mode or "standard") if row.get("connected") else None
    connected = bool(row.get("connected"))
    credentials_ready = credential_storage_ready()
    verified = bool(connected and row.get("active"))
    from src import meta_hub

    hub_ready = meta_hub.hub_configured()
    return {
        **row,
        "mode": mode,
        # A coexistence number keeps calls on the WhatsApp Business app, so the
        # Cloud API calling capability belongs to the standard path only.
        "calling": (mode == "standard") if mode else None,
        "enabled": meta_enabled() or byo_enabled() or hub_ready,
        "byo_enabled": byo_enabled(),
        "hub_configured": hub_ready,
        "coexistence_enabled": coexistence_enabled(),
        "official": True,
        "credentials_ready": credentials_ready,
        # `connected` means credentials are saved; `verified` means Meta's
        # Graph check (and webhook secrets) accepted them and the binding is
        # active. Readiness must not claim ready before that check.
        "verified": verified,
        "readiness": (
            "ready"
            if verified and credentials_ready
            else "verification_required"
            if connected
            else "channel_unbound"
        ),
        # Kompatibilitas UI lama: sistem sekarang 100% official, tidak ada QR.
        "writer": "official" if connected else None,
        "qr_seen": False,
        "drained": True,
    }


def binding_mode(tenant_id: str) -> str | None:
    """Mode onboarding (``standard``/``coexistence``) untuk tenant, bila terhubung."""
    tid = tenant_uuid(tenant_id)
    value = query(
        f"SELECT {_mode_of('meta_channels')} FROM public.meta_channels WHERE tenant_id='{tid}'"
    )
    return value or None


def binding_for_tenant(tenant_id: str) -> dict[str, Any] | None:
    """Baris binding siap pakai adapter (tanpa token terdekripsi)."""
    tid = tenant_uuid(tenant_id)
    raw = query(
        "SELECT coalesce(json_build_object('waba_id',waba_id,'phone_number_id',phone_number_id,"
        "'mode'," + _mode_of("meta_channels") + ","
        "'phone_number',(SELECT b.phone_number FROM public.channel_bindings b "
        "WHERE b.tenant_id=meta_channels.tenant_id AND b.channel='whatsapp' LIMIT 1),"
        "'display_name',(SELECT b.display_name FROM public.channel_bindings b "
        "WHERE b.tenant_id=meta_channels.tenant_id AND b.channel='whatsapp' LIMIT 1)"
        ")::jsonb::text,'null') "
        f"FROM public.meta_channels WHERE tenant_id='{tid}'"
    )
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    if not isinstance(row, dict) or not row.get("phone_number_id"):
        return None
    return {
        "tenant_id": tid,
        "channel": "whatsapp",
        "external_id": str(row["phone_number_id"]),
        "phone_number_id": str(row["phone_number_id"]),
        "waba_id": str(row.get("waba_id") or ""),
        "mode": row.get("mode") or "standard",
        "phone_number": row.get("phone_number"),
        "display_name": row.get("display_name"),
    }


def tenant_for_phone_number_id(phone_number_id: str) -> str | None:
    """Resolve webhook ``phone_number_id`` → tenant (None bila belum terdaftar)."""
    value = str(phone_number_id or "").strip()
    if not re.fullmatch(r"[0-9]{1,32}", value):
        return None
    try:
        raw = query(
            f"SELECT tenant_id FROM public.meta_channels WHERE phone_number_id='{value}' LIMIT 1"
        )
    except HTTPException:
        return None
    return tenant_uuid(raw.strip()) if raw.strip() else None


def _register_binding(
    tid: str,
    *,
    waba_id: str,
    phone_number_id: str,
    mode: str | None,
    verified: bool = True,
) -> None:
    """Daftarkan binding publik D-24 (best-effort; kegagalan tidak menggagalkan signup)."""
    binding_mode_value = mode or "standard"
    status = "active" if verified else "pending"
    try:
        query(
            "INSERT INTO public.channel_bindings AS b "
            "(tenant_id,channel,external_id,waba_id,mode,status,capabilities) "
            f"VALUES ('{tid}','whatsapp','{phone_number_id}','{waba_id}','{binding_mode_value}',"
            f"'{status}','{{\"voice\": true, \"messaging\": true}}'::jsonb) "
            "ON CONFLICT (channel,external_id) DO UPDATE SET "
            f"status='{status}', mode=excluded.mode, waba_id=excluded.waba_id, updated_at=now()"
        )
    except HTTPException:
        # Migrasi D-24 belum mendarat di lingkungan ini: vault tetap sumber kebenaran.
        return


def mark_binding_verified(tenant_id: str, *, verified: bool) -> None:
    """Reflect the latest Meta Graph verification in channel readiness.

    Saving new credentials resets the binding to ``pending``; a successful
    Verify connection marks it ``active``. A failed verification clears it so
    every surface (setup, settings, integrations, MCP) agrees.
    """
    tid = tenant_uuid(tenant_id)
    status = "active" if verified else "pending"
    try:
        query(
            "UPDATE public.channel_bindings "
            f"SET status='{status}', updated_at=now() "
            f"WHERE tenant_id='{tid}' AND channel='whatsapp'"
        )
    except HTTPException:
        return


def save_binding(
    tenant_id: str,
    waba_id: str,
    phone_number_id: str,
    access_token: str,
    mode: str | None = None,
) -> dict[str, Any]:
    """Simpan/ubah binding resmi. Token dienkripsi sebelum menyentuh SQL."""
    if not meta_enabled():
        raise HTTPException(409, "official onboarding unavailable")
    if (
        not all(re.fullmatch(r"[0-9]{1,32}", v) for v in (waba_id, phone_number_id))
        or not access_token
    ):
        raise HTTPException(422, "invalid official channel binding")
    if mode is not None and mode not in MODES:
        raise HTTPException(422, "invalid official onboarding mode")
    tid = tenant_uuid(tenant_id)
    encrypted = _cipher().encrypt(access_token.encode()).decode()
    # Pemanggil lama mengirim mode=None dan tetap memakai default kolom (standard).
    columns, values, update = "", "", "encrypted_token=excluded.encrypted_token,updated_at=now()"
    if mode is not None:
        columns = ",onboarding_mode"
        values = "," + literal(mode)
        update = (
            "encrypted_token=excluded.encrypted_token,"
            "onboarding_mode=excluded.onboarding_mode,updated_at=now()"
        )
    try:
        result = query(
            f"""WITH inserted AS (
          INSERT INTO public.meta_channels AS c (tenant_id,waba_id,phone_number_id,encrypted_token{columns})
          VALUES ('{tid}','{waba_id}','{phone_number_id}',{literal(encrypted)}{values})
          ON CONFLICT (tenant_id) DO UPDATE SET {update}
          WHERE c.waba_id=excluded.waba_id AND c.phone_number_id=excluded.phone_number_id
          RETURNING tenant_id) SELECT tenant_id FROM inserted"""
        )
    except HTTPException as exc:
        if query(
            f"SELECT 1 FROM public.meta_channels WHERE phone_number_id='{phone_number_id}' AND tenant_id<>'{tid}'"
        ):
            raise HTTPException(409, "phone already bound") from None
        raise exc
    if not result:
        raise HTTPException(409, "existing binding requires explicit migration")
    _register_binding(tid, waba_id=waba_id, phone_number_id=phone_number_id, mode=mode)
    return public_status(tid)


def _numeric_id(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not re.fullmatch(r"[0-9]{1,32}", text):
        raise HTTPException(422, f"invalid {field}")
    return text


def save_byo_binding(
    tenant_id: str,
    *,
    app_id: str,
    waba_id: str,
    phone_number_id: str,
    access_token: str,
    verify_token: str | None = None,
    mode: str | None = "standard",
) -> dict[str, Any]:
    """Save a self-hosted (BYO Meta app) binding without Tech Provider approval.

    The System User access token is encrypted with the same Fernet key used by
    :func:`save_binding`; ``app_id`` and the webhook ``verify_token`` are stored
    as non-secret metadata so the wizard can show readiness. The plain token is
    never written to the database, logs, or the response.
    """
    if not byo_enabled():
        raise HTTPException(409, "self-hosted Meta onboarding is disabled")
    app = _numeric_id(app_id, "app_id")
    waba = _numeric_id(waba_id, "waba_id")
    phone = _numeric_id(phone_number_id, "phone_number_id")
    token = access_token.strip() if isinstance(access_token, str) else ""
    if not token or len(token) > 4096:
        raise HTTPException(422, "invalid access_token")
    if verify_token is not None:
        if (
            not isinstance(verify_token, str)
            or not verify_token.strip()
            or len(verify_token) > 256
            or any(ord(char) < 32 for char in verify_token)
        ):
            raise HTTPException(422, "invalid verify_token")
        verify_token = verify_token.strip()
    selected_mode = mode or "standard"
    if selected_mode not in MODES:
        raise HTTPException(422, "invalid official onboarding mode")

    tid = tenant_uuid(tenant_id)
    encrypted = _cipher().encrypt(token.encode()).decode()
    try:
        result = query(
            f"""WITH upserted AS (
          INSERT INTO public.meta_channels AS c
            (tenant_id,waba_id,phone_number_id,encrypted_token,app_id,verify_token,
             onboarding_mode,onboarding_source)
          VALUES ('{tid}','{waba}','{phone}',{literal(encrypted)},{literal(app)},
                  {literal(verify_token)},{literal(selected_mode)},'byo')
          ON CONFLICT (tenant_id) DO UPDATE SET
            waba_id=excluded.waba_id,
            phone_number_id=excluded.phone_number_id,
            encrypted_token=excluded.encrypted_token,
            app_id=excluded.app_id,
            verify_token=excluded.verify_token,
            onboarding_mode=excluded.onboarding_mode,
            onboarding_source='byo',
            updated_at=now()
          RETURNING tenant_id) SELECT tenant_id FROM upserted"""
        )
    except HTTPException:
        if query(
            f"SELECT 1 FROM public.meta_channels WHERE phone_number_id='{phone}' AND tenant_id<>'{tid}'"
        ):
            raise HTTPException(409, "phone already bound to another business") from None
        raise
    if not result:
        raise HTTPException(409, "official channel binding not saved")
    # A saved BYO binding is not ready until Verify connection succeeds.
    _register_binding(
        tid, waba_id=waba, phone_number_id=phone, mode=selected_mode, verified=False
    )
    return public_status(tid)


def save_hub_binding(
    tenant_id: str,
    *,
    waba_id: str,
    phone_number_id: str,
    access_token: str,
    app_id: str | None = None,
    verify_token: str | None = None,
    mode: str | None = "standard",
) -> dict[str, Any]:
    """Save a binding delivered by the external Meta Hub (1-Click connect).

    The Hub never sends a browser session, so the route authenticates the
    request with ``X-VoiceNow-Hub-Signature`` and calls this function with the
    tenant the user chose on the Hub. The access token is encrypted with the
    same Fernet key as every other Meta credential and is never returned.

    ``onboarding_source`` is recorded as ``hub`` so an operator can tell a
    forwarded binding apart from a self-hosted BYO one. Hub mode has to be
    configured (``META_HUB_URL`` + ``META_HUB_SHARED_SECRET``); without it this
    function refuses, exactly like the enclosing route.
    """
    from src import meta_hub

    if not meta_hub.hub_configured():
        raise HTTPException(409, "Meta Hub forwarding is not configured")
    app = _numeric_id(app_id, "app_id") if app_id not in (None, "") else None
    waba = _numeric_id(waba_id, "waba_id")
    phone = _numeric_id(phone_number_id, "phone_number_id")
    token = access_token.strip() if isinstance(access_token, str) else ""
    if not token or len(token) > 4096:
        raise HTTPException(422, "invalid access_token")
    if verify_token is not None:
        if (
            not isinstance(verify_token, str)
            or not verify_token.strip()
            or len(verify_token) > 256
            or any(ord(char) < 32 for char in verify_token)
        ):
            raise HTTPException(422, "invalid verify_token")
        verify_token = verify_token.strip()
    selected_mode = mode or "standard"
    if selected_mode not in MODES:
        raise HTTPException(422, "invalid official onboarding mode")

    tid = tenant_uuid(tenant_id)
    encrypted = _cipher().encrypt(token.encode()).decode()
    app_value = literal(app) if app else "NULL"
    try:
        result = query(
            f"""WITH upserted AS (
          INSERT INTO public.meta_channels AS c
            (tenant_id,waba_id,phone_number_id,encrypted_token,app_id,verify_token,
             onboarding_mode,onboarding_source)
          VALUES ('{tid}','{waba}','{phone}',{literal(encrypted)},{app_value},
                  {literal(verify_token)},{literal(selected_mode)},'hub')
          ON CONFLICT (tenant_id) DO UPDATE SET
            waba_id=excluded.waba_id,
            phone_number_id=excluded.phone_number_id,
            encrypted_token=excluded.encrypted_token,
            app_id=coalesce(excluded.app_id, c.app_id),
            verify_token=coalesce(excluded.verify_token, c.verify_token),
            onboarding_mode=excluded.onboarding_mode,
            onboarding_source='hub',
            updated_at=now()
          RETURNING tenant_id) SELECT tenant_id FROM upserted"""
        )
    except HTTPException:
        if query(
            f"SELECT 1 FROM public.meta_channels WHERE phone_number_id='{phone}' AND tenant_id<>'{tid}'"
        ):
            raise HTTPException(409, "phone already bound to another business") from None
        raise
    if not result:
        raise HTTPException(409, "official channel binding not saved")
    _register_binding(tid, waba_id=waba, phone_number_id=phone, mode=selected_mode)
    return public_status(tid)


def byo_metadata(tenant_id: str) -> dict[str, Any] | None:
    """Non-secret BYO Meta configuration (no access token) for the owner UI."""
    tid = tenant_uuid(tenant_id)
    raw = query(
        "SELECT coalesce(json_build_object("
        "'waba_id',waba_id,'phone_number_id',phone_number_id,"
        "'app_id',to_jsonb(meta_channels)->>'app_id',"
        "'verify_token',to_jsonb(meta_channels)->>'verify_token',"
        "'source',to_jsonb(meta_channels)->>'onboarding_source',"
        "'mode'," + _mode_of("meta_channels") + ")::text,'null') "
        f"FROM public.meta_channels WHERE tenant_id='{tid}'"
    )
    if not raw or raw == "null":
        return None
    row = json.loads(raw)
    if not isinstance(row, dict) or not row.get("phone_number_id"):
        return None
    return {
        "app_id": row.get("app_id"),
        "waba_id": str(row.get("waba_id") or ""),
        "phone_number_id": str(row.get("phone_number_id") or ""),
        "verify_token": row.get("verify_token"),
        "source": row.get("source") or "tech_provider",
        "mode": row.get("mode") or "standard",
    }


def channel_credentials(tenant_id: str) -> tuple[str, str, str]:
    """(waba_id, phone_number_id, token) terdekripsi untuk adapter Graph API.

    Pemanggil WAJIB tidak mencetak elemen ketiga ke log/response.
    """
    tid = tenant_uuid(tenant_id)
    raw = query(
        f"SELECT json_build_array(waba_id,phone_number_id,encrypted_token) FROM public.meta_channels WHERE tenant_id='{tid}'"
    )
    if not raw:
        raise HTTPException(404, "official channel unavailable")
    waba, phone, token = json.loads(raw)
    try:
        return waba, phone, _cipher().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise HTTPException(503, "official channel credential unavailable") from exc


def capability_evidence_sql() -> str:
    """Activation predicate for a bound official channel (fail-closed).

    The hosted product verifies Meta Tech Provider signup evidence in a separate
    service; that table is not part of the open-source schema. A self-hosted
    deployment therefore opts in explicitly with ``META_CHANNEL_ACTIVATION``
    (``verified``) after completing Meta's own embedded-signup flow. Without that
    flag the predicate is false and no channel capability is granted.
    """
    if os.environ.get("META_CHANNEL_ACTIVATION", "").strip().lower() in ("verified", "active", "1"):
        return "true"
    return "false"


def event_key(kind: str, provider_id: str, marker: str = "") -> str:
    """Kunci idempotensi event webhook (64 hex, stabil lintas retry provider)."""
    return hashlib.sha256(
        json.dumps([kind, provider_id, marker], separators=(",", ":")).encode()
    ).hexdigest()


__all__ = [
    "MODES",
    "REQUIRED_PERMISSIONS",
    "binding_for_tenant",
    "binding_mode",
    "byo_enabled",
    "byo_metadata",
    "capability_evidence_sql",
    "channel_credentials",
    "coexistence_enabled",
    "credential_storage_ready",
    "decrypt_secret",
    "encrypt_secret",
    "event_key",
    "literal",
    "mark_binding_verified",
    "meta_enabled",
    "public_status",
    "query",
    "save_binding",
    "save_byo_binding",
    "save_hub_binding",
    "tenant_for_phone_number_id",
    "tenant_uuid",
]
