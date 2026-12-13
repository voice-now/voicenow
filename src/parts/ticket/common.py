"""Ticket engine — shared guards, tenant scope, unsaved result and relay.

Part of the :mod:`src.ticket` split; the facade re-exports every name here.
"""
from __future__ import annotations

import json

from src import speech_policy  # B1: satu pemilik ucapan status capture
from src.capture_status import NOT_SAVED


# FX-03: nama yang hanya berisi sapaan = nama belum ada (call_1790692998:
# model dipaksa create_ticket tanpa data lalu mengarang "Kak"/"Kak Rina").
_HONORIFIK_ONLY = frozenset({"kak", "pak", "bu", "mas", "mbak", "bang", "om", "sist"})


def _nama_honorifik(nama) -> bool:
    if nama is None:
        return False
    return str(nama).strip().strip(".,!? ").casefold() in _HONORIFIK_ONLY


def _call_id_of(args: dict) -> str | None:
    call_id = args.get("_call_id") or args.get("__call_id__")
    if not call_id or call_id == "unknown":
        try:
            from src.call_context import call_id_var as _cvar

            call_id = _cvar.get()
        except Exception:
            call_id = None
    return call_id if call_id and call_id != "unknown" else None


def _tenant_of(args: dict) -> str:
    tid = str(args.get("_tenant_id") or args.get("__tenant_id__") or "").strip()
    if not tid or tid == "unknown":
        import os

        tid = os.environ.get("TENANT_ID", "").strip()
    return tid or "default"


def _forward(tid: int) -> None:
    """NR-17: kirim state tiket panggilan ke host (dashboard pemilik) — thread latar,
    giliran bicara tak pernah menunggu jaringan."""
    import os
    import threading

    if not (os.environ.get("INGEST_KEY") and os.environ.get("TENANT_ID")):
        return  # host/dev: tiket sudah di SQLite yang dibaca dashboard

    def _run() -> None:
        try:
            from src.storage import _conn as _sconn, get_ticket_by_id
            from src.telemetry import report_ticket

            t = get_ticket_by_id(tid)
            if not t or not t.get("call_id") or t.get("tenant_id") != os.environ.get("TENANT_ID", "").strip():
                return
            slots = json.loads(t.get("slots_json") or "{}")
            with _sconn() as c:
                row = c.execute("SELECT caller FROM calls WHERE call_id=? AND tenant_id=?",
                                (t["call_id"], t["tenant_id"])).fetchone()
                events = c.execute('SELECT event_id FROM call_followup_events WHERE tenant_id=? AND call_id=? AND ticket_id=?',
                                   (t['tenant_id'], t['call_id'], tid)).fetchall()
            if events:
                import hashlib
                from src.telemetry import CALL_END_REQUEST_EVENT
                event_key = 'sha256:' + hashlib.sha256(CALL_END_REQUEST_EVENT.encode()).hexdigest()
                if len(events) != 1 or events[0]['event_id'] != event_key:
                    # Unknown legacy identity must never fall back to call-only
                    # upsert and silently target the original request.
                    return
                if t['status'] not in ('open', 'escalated'):
                    return  # a staff decision is never replayed as an AI write
                report_ticket({'call_id': t['call_id'], 'vertical': t['vertical'], 'status': 'open',
                               'slots': slots, 'followup_event_id': CALL_END_REQUEST_EVENT})
                return
            caller = str(row["caller"] or "").strip() if row else ""
            if caller:
                slots["penelepon"] = caller
                # ponytail: tabel dashboard menampilkan `nama`; tanpa nama → identitas WA
                # penelepon (nama kontak/nomor). Kolom khusus bila owner minta.
                slots.setdefault("nama", caller)
            report_ticket({"call_id": t["call_id"], "vertical": t["vertical"], "status": t["status"],
                           "notes": t.get("notes"), "slots": slots,
                           "escalation_reason": t.get("escalation_reason"),
                           "ai_summary": t.get("ai_summary")})
        except Exception as e:
            import sys

            print(f"[ticket] forward gagal (swallowed): {e}", file=sys.stderr)

    threading.Thread(target=_run, daemon=True, name="ticket-forward").start()


# Z01-R2: revisi atas tiket yang SUDAH ada gagal tersimpan (status staf, konflik,
# baris hilang, DB). Jaring lapis 3 tidak akan mengulang (tiket sudah ada), jadi
# penelepon tidak boleh dibiarkan percaya tambahan itu dicatat/diteruskan.
# B1: instruksi "belum tersimpan" = kebijakan bersama (text channel).
UNSAVED_INSTRUKSI = speech_policy.capture_instruction(NOT_SAVED, "text")


def _unsaved(error: str) -> dict:
    return {"ok": False, "error": error, "tidak_tersimpan": True, "instruksi": UNSAVED_INSTRUKSI}
