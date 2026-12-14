"""Meta routes — provider/channel status panel and the Meta webhook callback.

Imported by :mod:`src.unified_server_meta_routes`; see the package docstring of
:mod:`src.unified_server_meta_routes_parts` for the split layout.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

import src.unified_server_meta_routes as _facade  # late-bound patch seam
from src import inbox_wa, meta_channel, meta_events, meta_hub, meta_voice, meta_webhook_tokens
from src.channels import gate
from src.channels.registry import channel_catalog

from src.unified_server_meta_routes_parts.common import (
    PROVIDER_ENV_HINTS,
    _handshake_token_valid,
    _raw_body,
    _webhook_secret,
    _webhook_tenant,
    _webhook_token_payload,
    router,
)

def _provider_leg(entry: object) -> dict[str, Any]:
    """One safe, server-resolved provider leg; never a URL, key or raw error."""
    row = entry if isinstance(entry, dict) else {}
    configured = row.get("configured") is True
    capabilities = row.get("capabilities")
    safe_capabilities = (
        {
            str(name): value
            for name, value in capabilities.items()
            if isinstance(name, str) and isinstance(value, bool)
        }
        if isinstance(capabilities, dict)
        else {}
    )
    adapter = row.get("provider")
    adapter_text = str(adapter).strip() if configured and adapter else ""
    if (
        not adapter_text
        or "://" in adapter_text
        or "/" in adapter_text
        or any(char.isspace() for char in adapter_text)
    ):
        adapter_text = ""
    return {
        "configured": configured,
        "adapter": adapter_text[:80] if adapter_text else None,
        "capabilities": safe_capabilities,
    }


def _provider_inventory(status: dict[str, Any]) -> dict[str, Any]:
    """Additive inventory facts for chat and both live-call paths.

    This is a read-only projection of the registry and the calling seam. It
    never probes a provider, never starts a call and never copies a raw error.
    """
    legs = {
        kind: _provider_leg(status.get(kind))
        for kind in ("llm", "stt", "tts", "realtime")
    }
    calling = meta_voice.calling_status()
    media_bridge = str(calling.get("media_bridge") or "not_implemented")
    if media_bridge not in ("implemented", "not_implemented"):
        media_bridge = "not_implemented"
    proven = calling.get("proven") is True
    transport_ready = media_bridge == "implemented" and proven
    blocker = None if transport_ready else "media_bridge_unavailable"

    def path(path_legs: dict[str, dict[str, Any]]) -> dict[str, Any]:
        adapter_configured = all(leg["configured"] for leg in path_legs.values())
        missing_legs = [kind for kind, leg in path_legs.items() if not leg["configured"]]
        calls_supported = bool(transport_ready and adapter_configured)
        return {
            "adapter_configured": adapter_configured,
            "legs": path_legs,
            "missing_legs": missing_legs,
            "calls_supported": calls_supported,
            "available_for_live_calls": calls_supported,
            "tested": False,
            "blocker": blocker or ("adapter_not_configured" if missing_legs else None),
        }

    return {
        "chat": {
            "adapter_configured": legs["llm"]["configured"],
            "legs": {"llm": legs["llm"]},
            "catalog_state": "not_checked",
            "inference_state": "not_tested",
            "tested": False,
        },
        "voice_calls": {
            "transport": {
                # Actual inbound event path: events.process_event -> _process_call.
                # The start_call_conversation seam has no runtime caller yet; it is
                # a placeholder and never handles audio.
                "dispatcher": "src.meta_runtime_parts.events.process_event",
                "entry": "src.meta_runtime_parts.calls._process_call",
                "placeholder": "meta_voice.start_call_conversation",
                "placeholder_wired": False,
                "audio_handled": False,
                "media_bridge": media_bridge,
                "proven": proven,
                "ready": transport_ready,
                "blocker": blocker,
            },
            "realtime": path({"realtime": legs["realtime"]}),
            "cascade": path(
                {"stt": legs["stt"], "llm": legs["llm"], "tts": legs["tts"]}
            ),
        },
    }


@router.get("/providers/status")
def providers_status(request: Request) -> dict[str, Any]:
    """Non-secret provider availability for self-hosted operators (authenticated)."""
    _facade._actor(request)
    status = _facade.get_registry().status()
    return {
        **status,
        "env_hints": {kind: list(PROVIDER_ENV_HINTS.get(kind, [])) for kind in status},
        **_provider_inventory(status),
    }


@router.get("/integrations/meta/webhook-token")
def webhook_token(request: Request) -> JSONResponse:
    """Owner-only callback URL + tenant verify token for the Meta MCP path.

    The token is generated on first read (and kept across restarts). It is only
    a handshake value: accepting a webhook event still requires the app secret.
    """
    actor = _facade._owner(request)
    entry = meta_webhook_tokens.provision(actor.tenant_id)
    return _webhook_token_payload(request, entry, rotated=False)


@router.post("/integrations/meta/webhook-token/rotate")
def rotate_webhook_token(request: Request) -> JSONResponse:
    """Replace the tenant verify token; the previous one stops matching at once."""
    actor = _facade._owner(request)
    entry = meta_webhook_tokens.rotate(actor.tenant_id)
    return _webhook_token_payload(request, entry, rotated=True)


@router.get("/meta/webhook", response_class=PlainTextResponse)
def verify_callback(request: Request):
    """Handshake `hub.mode=subscribe` dari Meta (challenge dikembalikan apa adanya).

    Accepts the per-tenant dashboard token as well as the operator env token.
    """
    query = request.query_params
    token = query.get("hub.verify_token", "")
    if query.get("hub.mode") != "subscribe" or not _handshake_token_valid(token):
        raise HTTPException(403, "verification unavailable")
    return query.get("hub.challenge", "")


def _delivery(raw: bytes) -> dict[str, Any]:
    """Parse one webhook body that already failed or passed its signature gate."""
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(400, "invalid callback") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entry"), list):
        raise HTTPException(400, "invalid callback")
    return data


@router.post("/meta/webhook")
async def webhook(request: Request):
    """Terima notifikasi Meta setelah verifikasi HMAC atas **raw body**.

    Fail-closed: secret kosong, tanda tangan hilang/salah, atau body kebesaran →
    403/413. The body is parsed once to resolve which business the delivery
    belongs to, because that business may hold the App secret saved by the
    wizard (D8). The HMAC is checked against that key before the adapter or the
    runtime sees anything, so an unsigned delivery is still rejected.

    Two mutually exclusive modes share this endpoint:

    * Direct (``X-Hub-Signature-256``) — the existing Meta app path, checked
      exactly as before and never weakened.
    * Hub-forwarded (``X-VoiceNow-Hub-Signature``) — only when
      ``META_HUB_URL`` + ``META_HUB_SHARED_SECRET`` are configured. The MAC
      covers ``<unix_ts>.<raw_body>`` and the timestamp must be inside the
      replay window. A request carrying a direct signature is always checked
      in direct mode; it never falls back to the hub key.
    """
    direct = request.headers.get(meta_hub.DIRECT_SIGNATURE_HEADER, "")
    forwarded = request.headers.get(meta_hub.HUB_SIGNATURE_HEADER, "")
    if direct:
        if len(direct) != 71 or not direct.startswith("sha256="):
            raise HTTPException(403, "invalid signature")
        raw = await _raw_body(request)
        data = _delivery(raw)
        tenant = _webhook_tenant(data)
        secret = _webhook_secret(tenant)
        if not secret or not meta_hub.verify_direct_signature(raw, direct, secret):
            raise HTTPException(403, "invalid signature")
    elif forwarded:
        if not meta_hub.hub_configured():
            raise HTTPException(403, "invalid signature")
        raw = await _raw_body(request)
        if not meta_hub.verify_hub_signature(raw, forwarded, meta_hub.hub_secret()):
            raise HTTPException(403, "invalid signature")
        data = _delivery(raw)
    else:
        raise HTTPException(403, "invalid signature")
    return await meta_events.ingest_async(data)


@router.get("/integrations/meta")
def status(request: Request) -> dict[str, Any]:
    """Status kanal resmi + katalog kanal + status panggilan (tanpa token)."""
    actor = _facade._owner(request)
    try:
        channel_status = meta_channel.public_status(actor.tenant_id)
    except HTTPException as exc:
        if exc.status_code >= 500:
            raise
        channel_status = {"connected": False, "enabled": meta_channel.meta_enabled()}
    ready, reason = inbox_wa.readiness(actor.tenant_id)
    return {
        **channel_status,
        "inbox": {"ready": ready, "reason": reason},
        "calling": meta_voice.calling_status(),
        "seam": meta_voice.seam_status(),
        "channels": channel_catalog(),
        "concurrency": gate.global_concurrency_pressure(),
    }


@router.get("/integrations/channels")
def channels(request: Request) -> dict[str, Any]:
    """Katalog kanal untuk kartu Integrasi (WhatsApp aktif, lainnya Segera Hadir)."""
    _facade._owner(request)
    return {"items": channel_catalog()}


@router.get("/integrations/meta/pending")
def pending(request: Request) -> dict[str, Any]:
    """Pekerjaan staf yang menunggu: thread human/opt-out + pesan keluar gagal."""
    actor = _facade._owner(request)
    threads: list[dict[str, Any]] = []
    try:
        threads = inbox_wa.pending_threads(actor.tenant_id)
    except inbox_wa.InboxStoreUnavailable:
        raise HTTPException(503, "inbox unavailable") from None
    except inbox_wa.InboxError:
        raise HTTPException(422, "invalid tenant") from None
    return {
        # `items` dipertahankan untuk klien lama (dulu: intent rekonsiliasi kirim).
        "items": [],
        "incoming": threads,
        "reason": "official_only",
    }


__all__ = ["router"]
