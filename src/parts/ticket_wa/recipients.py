"""Ticket WhatsApp — server-side recipient identity and staff-facing view.

Part of the :mod:`src.ticket_wa` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re
import sys


# ---------------------------------------------------------------------------
# Identitas penerima (server-side only)
# ---------------------------------------------------------------------------


def resolve_recipient(call_id: str | None, tenant_id: str) -> str | None:
    """Penerima = calls.caller milik call_id (DB lokal host/container).
    None bila panggilan tak ada/tanpa identitas — intent ditolak 422.

    calls.caller bisa berisi NAMA KONTAK (bukan nomor) bila penelepon tersimpan
    di kontak perangkat; mengirim ke nama bukan identitas penerima yang sah
    (transport menormalkan digit → kosong → gagal). Nilai non-nomor ditolak di
    sini supaya staf melihat "penerima belum terverifikasi" sebelum mengantre,
    bukan kegagalan kirim yang tidak jelas. Akar data (JID numerik saat call)
    adalah integrasi sesi voice agent; lihat runs/AIH-INBOX-20261103.
    """
    if not call_id or call_id == "unknown" or not tenant_id:
        return None
    from src.storage import _conn

    if call_id.startswith("chat-"):
        # Batch 3: a chat-captured request belongs to its AI Inbox conversation; the
        # conversation key (digits or name:<title>) is what the verified sender accepts.
        try:
            with _conn() as c:
                row = c.execute(
                    """SELECT l.conversation_id FROM tickets t JOIN inbox_ticket_links l
                       ON l.tenant_id = t.tenant_id AND l.ticket_id = t.id
                       WHERE t.tenant_id = ? AND t.call_id = ? ORDER BY t.id DESC LIMIT 1""",
                    (tenant_id, call_id)).fetchone()
        except Exception as e:
            print(f"[ticket-wa] baca penerima chat gagal: {e}", file=sys.stderr)
            return None
        return row[0] if row else None

    try:
        with _conn() as c:
            row = c.execute(
                "SELECT caller FROM calls WHERE call_id = ? AND tenant_id = ?",
                (call_id, tenant_id),
            ).fetchone()
    except Exception as e:
        print(f"[ticket-wa] baca penerima gagal: {e}", file=sys.stderr)
        return None
    caller = str(row["caller"]).strip() if row and row["caller"] else ""
    # An opaque Cloud API peer is usable only when the verified tenant runtime
    # stored this official call and the signed inbound chat proves the same peer.
    if str(call_id).startswith('wa-meta-') and caller.startswith('meta:'):
        from src.meta_runtime import verified_contact
        with _conn() as c:
            return caller if verified_contact(c, tenant_id, caller) else None
    if not caller or re.search(r"[A-Za-z]", caller) or len(re.sub(r"\D", "", caller)) < 8:
        return None
    return caller


def recipient_view(call_id: str | None, tenant_id: str) -> dict:
    """Penerima seperti yang AKAN dipakai transport, untuk ditinjau staf.

    status: verified (nomor = thread WhatsApp terverifikasi; send_chat_reply
    akan mengirim), number_unverified (nomor tercatat tapi transport menolak
    thread yang belum terverifikasi), label_only (panggilan hanya mencatat nama
    tampilan — bukan nomor), missing. label = nama tampilan apa adanya tanpa '~'
    (hanya untuk konteks staf, tidak pernah menjadi penerima)."""
    recipient = resolve_recipient(call_id, tenant_id)
    if recipient:
        found = _verified_conversation(tenant_id, recipient)
        if found and found[1].get('official_window_closed'):
            return {'recipient':recipient, 'recipient_status':'verified', 'recipient_label':None,
                    'send_blocker':'official_window_closed'}
        # A saved-contact chat is keyed by its title: show that title, never the key.
        label = found[1]["title"] if found and recipient.startswith("name:") else None
        return {"recipient": recipient, "recipient_status": "verified" if found else "number_unverified",
                "recipient_label": label}
    label = None
    if call_id and tenant_id:
        from src.storage import _conn

        try:
            with _conn() as c:
                row = c.execute("SELECT caller FROM calls WHERE call_id = ? AND tenant_id = ?",
                                (call_id, tenant_id)).fetchone()
            label = (str(row["caller"]).strip().lstrip("~").strip() or None) if row and row["caller"] else None
        except Exception:
            label = None
    return {"recipient": None, "recipient_status": "label_only" if label else "missing",
            "recipient_label": label}


def _verified_conversation(tenant_id: str, recipient: str):
    """Thread yang sudah diverifikasi adapter inbox, atau ``None``.

    D-24 memakai inbox Meta (SA2). Modul inbox bisa belum ada / berubah kontrak saat
    Wave 2, jadi lookup ini **defensif**: tidak ada modul = belum terverifikasi, bukan
    error 500 di halaman tiket. ``staff_verified_conversation`` mengembalikan
    ``(row, meta)`` dengan ``meta['official_window_closed']`` dan ``meta['title']``.
    """
    try:
        from src import inbox_wa  # type: ignore
        from src.storage import _conn

        mode = getattr(inbox_wa, "mode", None)
        verify = getattr(inbox_wa, "staff_verified_conversation", None)
        if not callable(mode) or not callable(verify) or not mode():
            return None
        with _conn() as c:
            return verify(c, tenant_id, recipient)
    except Exception:  # noqa: BLE001 - verifikasi penerima tidak boleh mematikan tiket
        return None
