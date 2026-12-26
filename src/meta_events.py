"""Ingest webhook Meta → adapter kanal → Human Inbox → pipeline runtime.

Stateless: tidak ada lease/ack container, tidak ada `meta_channel_events` yang
di-polling. Payload ditandatangani diverifikasi router, lalu:

1. resolve tenant dari ``phone_number_id`` (satu tenant per nomor);
2. adapter WhatsApp menormalkan payload (pesan/status/panggilan + field
   Coexistence yang masih menunggu izin Meta);
3. event diproses :func:`src.meta_runtime.process_events` (gate usage →
   ElevenLabs atau Human Inbox);
4. field yang belum boleh diproses dicatat sebagai bukti "menunggu izin" di
   ``meta_channel_events`` (kind ``sync``) supaya owner melihat statusnya.

Bentuk payload yang belum terbukti tidak pernah membuat webhook gagal (Meta akan
retry seluruh batch); kegagalan penyimpanan tetap terlihat sebagai error 503.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Mapping

from fastapi import HTTPException

from src.channels.whatsapp_meta import ADAPTER as whatsapp_adapter
from src.meta_channel import event_key, literal, query, tenant_uuid
from src import meta_runtime

log = logging.getLogger(__name__)

ASSET = re.compile(r"[0-9]{1,32}")

# Field webhook yang tidak diproses sebagai lalu lintas baru.
FIELDS = (
    "messages",
    "calls",
    "history",
    "smb_app_state_sync",
    "smb_message_echoes",
    "account_update",
)
RECONNECT_MARKERS = {"PARTNER_REMOVED", "ACCOUNT_OFFBOARDED"}
HISTORY_DECLINED = 2593109


def _note_sync(tenant: str, *, kind: str, key: str, payload: dict[str, Any]) -> None:
    """Catat bukti bookkeeping (pending field/sync/reconnect) tanpa menjawab AI."""
    try:
        query(
            f"""INSERT INTO public.meta_channel_events AS e
            (tenant_id,event_key,kind,payload,completed_at)
            VALUES ('{tenant_uuid(tenant)}','{key}',{literal(kind)},{literal(json.dumps(payload, ensure_ascii=False))}::jsonb,now())
            ON CONFLICT DO NOTHING"""
        )
    except HTTPException:
        # Tabel ledger legacy boleh belum ada; ingest tetap jalan (stateless).
        return


def _tenant_for(waba: str, phone: str) -> str | None:
    """Tenant untuk kombinasi WABA + nomor (WABA saja tidak cukup)."""
    rows = query(
        f"""SELECT c.tenant_id FROM public.meta_channels c
        JOIN public.tenants t ON t.id=c.tenant_id
        WHERE c.waba_id='{waba}' AND c.phone_number_id='{phone}'
          AND t.status NOT IN ('suspended','expired','deleted')"""
    )
    value = (rows or "").strip().splitlines()
    return tenant_uuid(value[0].strip()) if value and value[0].strip() else None


def _account_update(waba: str, value: Mapping[str, Any]) -> None:
    """Penanda reconnect (PARTNER_REMOVED/ACCOUNT_OFFBOARDED) untuk owner."""
    marker = None
    for source in (value.get("account_update"), value.get("waba_info"), value):
        if isinstance(source, Mapping):
            candidate = source.get("event")
            if candidate in RECONNECT_MARKERS:
                marker = str(candidate)
                break
    if not marker:
        return
    metadata = value.get("metadata") if isinstance(value.get("metadata"), Mapping) else {}
    phone = str(metadata.get("phone_number_id") or "")
    if phone and not ASSET.fullmatch(phone):
        phone = ""
    scope = f"c.waba_id={literal(waba)}" + (f" AND c.phone_number_id={literal(phone)}" if phone else "")
    rows = query(
        f"SELECT c.tenant_id FROM public.meta_channels c JOIN public.tenants t ON t.id=c.tenant_id "
        f"WHERE {scope} AND t.status NOT IN ('suspended','expired','deleted')"
    )
    for row in (rows or "").splitlines():
        tenant = row.strip()
        if not tenant:
            continue
        _note_sync(
            tenant,
            kind="sync",
            key=event_key("sync", phone or waba, marker),
            payload={"field": "account_update", "event": marker, "waba_id": waba},
        )


def _history_declined(value: Mapping[str, Any]) -> bool:
    """TODO(verify): envelope error 2593109 belum ada di referensi resmi."""
    candidates: list[Any] = []
    if isinstance(value.get("errors"), list):
        candidates.extend(value["errors"])
    for name in ("history", "messages"):
        rows = value.get(name)
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, Mapping) and isinstance(row.get("errors"), list):
                    candidates.extend(row["errors"])
    return any(
        isinstance(entry, Mapping) and str(entry.get("code")) == str(HISTORY_DECLINED)
        for entry in candidates
    )


def _envelope(waba: str, field: str, value: Mapping[str, Any]) -> dict[str, Any]:
    """Bungkus satu `change` menjadi envelope webhook yang dipahami adapter."""
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": waba, "changes": [{"field": field, "value": value}]}],
    }


def _parse_entry(tenant: str, waba: str, field: str, value: Mapping[str, Any]) -> Any:
    """Parse satu perubahan webhook untuk tenant; catat field yang masih pending."""
    parsed = whatsapp_adapter.parse(_envelope(waba, field, value), tenant_id=tenant)
    for pending in parsed.pending:
        _note_sync(
            tenant,
            kind="sync",
            key=event_key("pending", pending.field, pending.reason),
            payload={
                "field": pending.field,
                "reason": pending.reason,
                "detail": pending.detail,
            },
        )
    return parsed


def _result(tenant: str, parsed: Any, outcomes: list[Any]) -> dict[str, Any]:
    return {
        "tenant_id": tenant,
        "events": [outcome.to_payload() for outcome in outcomes],
        "pending": parsed.pending_payload(),
        "unsupported": list(parsed.unsupported),
        "contacts": [{"wa_id": c.wa_id, "name": c.name} for c in parsed.contacts],
    }


def _changes(body: Mapping[str, Any]):
    """Iterasi (tenant, field, value) dari body webhook; bentuk asing dilewati."""
    if not isinstance(body, Mapping) or body.get("object") != "whatsapp_business_account":
        return
    entries = body.get("entry")
    if not isinstance(entries, list):
        return
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        waba = str(entry.get("id") or "")
        if not ASSET.fullmatch(waba):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, Mapping) or change.get("field") not in FIELDS:
                continue
            field = str(change.get("field"))
            value = change.get("value")
            if not isinstance(value, Mapping):
                continue
            if field == "account_update":
                _account_update(waba, value)
                continue
            metadata = value.get("metadata")
            phone = str(metadata.get("phone_number_id") or "") if isinstance(metadata, Mapping) else ""
            if not ASSET.fullmatch(phone):
                continue
            tenant = _tenant_for(waba, phone)
            if not tenant:
                continue
            if field == "history" and _history_declined(value):
                _note_sync(
                    tenant,
                    kind="sync",
                    key=event_key("history_declined", phone, str(HISTORY_DECLINED)),
                    payload={"field": "history", "declined": True, "code": HISTORY_DECLINED},
                )
            yield tenant, waba, field, value


async def ingest_async(body: Mapping[str, Any]) -> dict[str, Any]:
    """Terima satu body webhook Meta (sudah lolos verifikasi tanda tangan)."""
    if isinstance(body, Mapping) and body.get("object") in ("page", "instagram"):
        from src.meta_social_events import ingest_async as ingest_social_async

        return await ingest_social_async(body)
    results: list[dict[str, Any]] = []
    for tenant, waba, field, value in _changes(body):
        try:
            parsed = _parse_entry(tenant, waba, field, value)
            outcomes = await meta_runtime.process_events(tenant, parsed.events)
            results.append(_result(tenant, parsed, outcomes))
        except Exception as exc:  # noqa: BLE001 — satu perubahan gagal tidak menggagalkan batch
            log.warning("webhook change could not be processed (%s)", type(exc).__name__)
            results.append({"tenant_id": tenant, "error": type(exc).__name__})
    return {"received": True, "results": results}


def ingest(body: Mapping[str, Any]) -> dict[str, Any]:
    """Versi sinkron untuk threadpool/uji; JANGAN dipanggil di dalam event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(ingest_async(body))
    raise HTTPException(500, "ingest must run off the event loop (use ingest_async)")


__all__ = ["FIELDS", "HISTORY_DECLINED", "RECONNECT_MARKERS", "ingest", "ingest_async"]
