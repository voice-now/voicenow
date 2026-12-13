"""Ticket WhatsApp — channel seam, sender loop and actor fence.

Part of the :mod:`src.ticket_wa` split; the facade re-exports every name here.
"""
from __future__ import annotations

import os
import threading

_sender_tick_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Sender worker (loop WA existing; flag WA_TICKET_SENDER default OFF)
# ---------------------------------------------------------------------------


class ChannelSendUnavailable(RuntimeError):
    """Seam kanal Meta belum tersedia — pengiriman tidak bisa dilakukan.

    Bertipe supaya pemanggil melaporkan ``503``/antre, bukan menganggap terkirim.
    """

    code = "channel_send_unavailable"


def ticket_sender_enabled() -> bool:
    return os.environ.get("WA_TICKET_SENDER", "0") == "1"


def _whatsapp_binding(tenant_id: str) -> dict | None:
    """Baris ``channel_bindings`` WhatsApp aktif tenant, atau ``None``.

    Adapter Meta memerlukan baris binding sebagai argumen (bukan tenant_id), jadi
    transport tiket membacanya dari DB — sumber kebenaran yang sama dengan
    :mod:`src.tenant_status`.
    """
    from src.control_plane import db

    esc = str(tenant_id).replace("'", "''")
    raw = db.psql(
        "SELECT jsonb_build_object("
        "'id', id::text, 'tenant_id', tenant_id::text, 'channel', channel, "
        "'external_id', external_id, 'waba_id', waba_id, 'display_name', display_name, "
        "'phone_number', phone_number, 'mode', mode, 'status', status, "
        "'capabilities', capabilities, 'credentials_ref', credentials_ref)::text "
        "FROM public.channel_bindings "
        f"WHERE tenant_id = '{esc}' AND channel = 'whatsapp' AND status = 'active' "
        "ORDER BY updated_at DESC LIMIT 1",
        tuples_only=True,
    ).strip()
    if not raw or raw == "null":
        return None
    try:
        import json as _json

        parsed = _json.loads(raw)
    except Exception:  # noqa: BLE001
        return None
    return parsed if isinstance(parsed, dict) else None


def send_via_channel(tenant_id: str, recipient: str, message: str,
                     *, idempotency_key: str | None = None) -> str:
    """Kirim satu pesan teks tiket lewat seam kanal Meta. Return ``sent|failed_pre_send``.

    Kontrak seam (SA2 `src/channels/whatsapp_meta.send_text`) adalah **async** dan
    menerima baris ``channel_bindings``, bukan ``tenant_id``. Sender tiket sinkron,
    jadi coroutine dijalankan dengan ``asyncio.run`` di thread pemanggil.

    Raises
    ------
    ChannelSendUnavailable
        Modul kanal belum ada, binding WhatsApp aktif tidak ada, atau dipanggil di
        dalam event loop yang sudah berjalan.
    """
    try:
        from src.channels.whatsapp_meta import send_text  # type: ignore
    except Exception as e:  # noqa: BLE001 - Wave 2 belum mendarat
        raise ChannelSendUnavailable(
            f"src.channels.whatsapp_meta.send_text belum tersedia ({type(e).__name__})"
        ) from None
    if not callable(send_text):
        raise ChannelSendUnavailable("src.channels.whatsapp_meta.send_text bukan callable")
    binding = _whatsapp_binding(tenant_id)
    if not binding:
        raise ChannelSendUnavailable(
            f"binding WhatsApp aktif tidak ada untuk tenant {tenant_id}"
        )
    import asyncio

    try:
        result = asyncio.run(
            send_text(binding, recipient, message, idempotency_key=idempotency_key)
        )
    except RuntimeError as e:
        if "event loop" not in str(e).lower():
            raise
        raise ChannelSendUnavailable("sender sinkron dipanggil di dalam event loop") from None
    status = getattr(result, "status", None)
    ok = getattr(result, "ok", None)
    if ok is True or status == "sent":
        return "sent"
    return "failed_pre_send"


def process_pending_intents(tenant_id: str, limit: int = 5) -> int:
    """Kirim intent tiket pending lewat seam kanal Meta. Return jumlah TERKIRIM.

    REVIEW-01 R1/R2 dipertahankan: claim MENGATKAN payload/revision yang dibaca (revisi
    yang committed di antara select dan claim menolak claim lama). Outcome per intent:
    ``sent`` → complete sent; ``failed_pre_send`` → complete failed (aman di-retry staf);
    selain itu → DIBIARKAN unknown tanpa auto-resend (rekonsiliasi staf).

    ``tenant_id`` eksplisit (bukan ``TENANT_ID`` env container) karena proses sekarang
    melayani banyak tenant.
    """
    if not ticket_sender_enabled():
        return 0
    # last_send_outcome sudah tidak ada; lock tetap mencegah dua tick di proses ini
    # memproses intent yang sama bersamaan.
    if not _sender_tick_lock.acquire(blocking=False):
        return 0
    try:
        return _process_pending_intents_locked(tenant_id, limit=limit)
    finally:
        _sender_tick_lock.release()


# D-24: `src/channel_ownership.py` (fence penulis ganda QR vs official) dihapus.
# Pemeriksaan aktor staf tetap dibutuhkan sebelum efek keluar, jadi fungsinya
# dipindah ke sini apa adanya (fail-closed: akses tak terbaca = jangan kirim).


def _actor_dispatch_state(tenant: str, stored_actor: str | None) -> str:
    """Cek aktor staf tepat sebelum efek keluar (``active``/``revoked``/``unavailable``).

    Fail-closed: aktor tak dikenal atau akses staf tak terbaca → ``unavailable``.
    """
    from uuid import UUID

    value = str(stored_actor or "")
    tagged = value.startswith("user:")
    try:
        actor = str(UUID(value.removeprefix("user:")))
    except ValueError:
        # Baris tiket lama menyimpan email (owner-only) atau tanpa aktor (STOP sistem).
        return "revoked" if tagged else "active"
    configured = os.environ.get("TENANT_ID", "").strip()
    if configured and configured != tenant:
        return "revoked"
    from src.tenant_staff_access import actor_for

    try:
        member = actor_for(actor, tenant)
    except Exception:  # noqa: BLE001 — akses staf tak terbaca = jangan kirim
        return "unavailable"
    if member is None:
        return "revoked"
    role = getattr(member, "role", None)
    return "active" if role in ("staff", "owner") else "unavailable"


def _process_pending_intents_locked(tenant_id: str, limit: int = 5) -> int:
    from src.storage import ticket_wa as twa

    if not tenant_id:
        return 0
    sent = 0
    for intent in twa.list_pending_intents(tenant_id, limit=max(1, int(limit))):
        member = _actor_dispatch_state(tenant_id, intent.get("created_by"))
        if member == "unavailable":
            continue
        intent_id = intent["id"]
        intent_revision = intent["revision"]
        intent_message = intent["message"]
        intent_recipient = intent["recipient"] or ""
        attempt_token = __import__("uuid").uuid4().hex
        if not twa.claim_intent(intent_id, intent_revision, intent_message, attempt_token):
            continue  # payload berubah/diklaim worker lain — baca ulang tick berikut
        if member == "revoked":
            twa.complete_attempt(intent_id, attempt_token, "failed", "actor_revoked", "failed")
            continue
        twa.touch_attempt(intent_id, attempt_token)
        try:
            if not twa.intent_owned_by(intent_id, attempt_token):
                twa.add_intent_event(intent_id, "attempt-result", "fenced: ownership lepas sebelum dispatch")
                continue
            outcome = send_via_channel(tenant_id, intent_recipient, intent_message)
        except ChannelSendUnavailable as e:
            twa.add_intent_event(intent_id, "attempt-result", f"channel unavailable: {e}")
            twa.complete_attempt(intent_id, attempt_token, "failed", "channel_unavailable", "failed")
            continue
        except Exception as e:  # noqa: BLE001 - hasil tidak pasti: biarkan unknown
            twa.add_intent_event(
                intent_id, "attempt-result", f"exception: {type(e).__name__}"
            )
            continue
        if outcome == "sent":
            if twa.complete_attempt(intent_id, attempt_token, "sent", event_kind="sent"):
                sent += 1
            else:
                twa.add_intent_event(intent_id, "attempt-result", "fenced: ownership dilepas saat dispatch")
        elif outcome == "failed_pre_send":
            if member == "unavailable":
                twa.hold_before_submit(intent_id, attempt_token)
                continue
            twa.complete_attempt(
                intent_id, attempt_token, "failed",
                detail="actor_revoked" if member == "revoked" else "gagal sebelum kirim (kanal Meta)",
                event_kind="failed",
            )
        else:
            twa.add_intent_event(
                intent_id, "attempt-result", "unknown outcome — menunggu rekonsiliasi staf"
            )
    return sent
