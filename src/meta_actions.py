"""Aksi keluar resmi (teks + kendali panggilan) lewat adapter kanal.

D-24 menghapus kunci route/writer `qr|draining|validation|official` dan jembatan
container. Modul ini sekarang tipis:

* validasi bentuk aksi;
* resolusi binding tenant (``channel_bindings``/vault kredensial);
* panggilan adapter WhatsApp (satu-satunya jalur Graph API);
* pencatatan idempotensi di Human Inbox (``intent_id`` = kunci unik).

Otorisasi tetap milik pemanggil (route owner/staf). Tidak ada token yang
pernah dicetak.
"""

from __future__ import annotations

import logging
from typing import Any, Literal

from pydantic import BaseModel, Field

from src import inbox_wa
from src.provider_errors import sanitize_provider_error

log = logging.getLogger(__name__)


class MetaAction(BaseModel):
    """Satu aksi keluar untuk satu penerima (bentuk lama dipertahankan)."""

    tenant_id: str
    operation: Literal["text", "pre_accept", "accept", "terminate"]
    intent_id: str = Field(min_length=1, max_length=180)
    to: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:+-]+$")
    text: str | None = Field(default=None, max_length=4096)
    call_id: str | None = Field(default=None, max_length=256)
    sdp: str | None = Field(default=None, max_length=100000)
    purpose: Literal["inbox", "staff-ticket"] = "inbox"


def _binding(tenant: str) -> dict[str, Any] | None:
    from src.meta_channel import binding_for_tenant

    try:
        return binding_for_tenant(tenant)
    except Exception:  # noqa: BLE001 — binding tak terbaca = status bertipe
        return None


def _status_of(result: Any) -> str:
    if result.ok:
        return "accepted"
    return "template_required" if result.status == "template_required" else "failed"


async def send_action(action: MetaAction) -> dict[str, Any]:
    """Jalankan aksi keluar; hasil selalu dict bertipe (tanpa exception Graph).

    Balasan teks staf sehari-hari memakai :func:`src.inbox_wa.send_staff_reply`
    (menyimpan thread + jendela 24 jam). Fungsi ini untuk aksi bertarget dengan
    ``intent_id`` eksplisit, termasuk kendali panggilan.
    """
    if action.operation == "text":
        from src.channels.registry import get_adapter

        binding = _binding(action.tenant_id)
        if binding is None:
            return {"status": "failed", "reason": "channel_unavailable", "provider_id": None}
        adapter = get_adapter("whatsapp")
        text = (action.text or "").strip()
        if not text:
            return {"status": "failed", "reason": "empty_text", "provider_id": None}
        conversation = inbox_wa.conversation_id_of(action.to)
        try:
            inbound = inbox_wa.last_inbound_at(action.tenant_id, conversation)
        except Exception:  # noqa: BLE001
            inbound = None
        result = await adapter.send_text(
            binding, conversation, text, last_inbound_at=inbound, idempotency_key=action.intent_id
        )
        try:
            inbox_wa.record_outbound(
                action.tenant_id,
                conversation=conversation,
                text=text,
                sender="staff",
                idempotency_key="out:" + action.intent_id,
                status="sent" if result.ok else result.status,
                provider_message_id=result.provider_message_id,
                provider_error=(
                    None
                    if result.ok
                    else sanitize_provider_error(result.error_code or result.detail)
                ),
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("outbound audit failed (%s)", type(exc).__name__)
        return {
            "status": _status_of(result),
            "provider_id": result.provider_message_id,
            "reason": sanitize_provider_error(result.detail) or "",
        }

    call_id = (action.call_id or "").strip()
    if not call_id:
        return {"status": "failed", "reason": "missing_call_id", "provider_id": None}
    from src import meta_voice

    result = await meta_voice.answer_call(
        action.tenant_id, call_id, sdp_answer=action.sdp, action=action.operation,
    )
    return {
        "status": _status_of(result) if result.ok else "failed",
        "provider_id": result.provider_message_id,
        "reason": sanitize_provider_error(
            result.detail or result.error_code or "calling_unproven"
        )
        or "calling_unproven",
    }


def send(action: MetaAction, authorization: str | None = None) -> dict[str, Any]:
    """Versi sinkron untuk threadpool (JANGAN dipanggil di dalam event loop)."""
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(send_action(action))
    raise RuntimeError("meta_actions.send must run off the event loop (use send_action)")


__all__ = ["MetaAction", "send", "send_action"]
