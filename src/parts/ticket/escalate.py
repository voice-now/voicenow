"""Ticket engine — NR-04 ask-for-staff and the per-call duplicate guard.

Part of ``src/ticket.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import json
from typing import Any

from src import speech_policy
from src.ticket import (  # shared namespace, loaded before this part
    _call_id_of,
    _forward,
    _tenant_of,
    _unsaved,
)


def escalate(args: dict, profile: dict) -> dict:
    """NR-04: catat permintaan "minta dihubungi staf" untuk PANGGILAN INI.

    Dulu menandai tiket terbaru vertical (bisa milik penelepon lain) dan di
    jalur WA pipeline langsung memutus telepon sebelum kalimat serah-terima
    terucap. Kini tiket panggilan ini (mis. booking) ditandai escalated; bila
    belum ada, tiket baru dibuat — nomor penelepon tertaut lewat call_id."""
    if not isinstance(args, dict):
        return {"ok": False, "error": "args required (dict)"}
    reason = str(args.get("reason") or "").strip() or "minta dihubungi staf"
    summary = str(args.get("summary") or "").strip() or None
    call_id = _call_id_of(args)
    tenant = _tenant_of(args)
    slots_json = json.dumps({"kebutuhan": "minta dihubungi staf", "alasan": reason}, ensure_ascii=False)
    from src.storage import (
        _conn as _sconn, escalate_call_ticket, insert_call_ticket_if_absent, insert_ticket,
    )
    try:
        if call_id is None:
            tid = insert_ticket(
                vertical=profile["vertical"], call_id=None, slots_json=slots_json,
                status="escalated", notes=reason, tenant_id=tenant,
                escalation_reason=reason, ai_summary=summary,
            )
        else:
            # Z01-REVIEW03: ter-scope (tenant, call) — tiket tenant lain dengan
            # call_id bentrok tidak disentuh; tiket yang sudah final staf
            # (confirmed/completed/cancelled) tidak dibuka ulang (UPDATE bersyarat).
            tid, created = insert_call_ticket_if_absent(
                tenant, call_id, profile["vertical"], slots_json, status="escalated",
                notes=reason, escalation_reason=reason, ai_summary=summary,
            )
            if not created and not escalate_call_ticket(tid, tenant, call_id, reason, summary):
                with _sconn() as _c:
                    row = _c.execute("SELECT status FROM tickets WHERE id=?", (tid,)).fetchone()
                return _unsaved(f"tiket_status_{row['status']}" if row else "tiket_hilang")
    except Exception as e:
        return {"ok": False, "error": f"db_unavailable: {e}"}
    _forward(tid)
    return {
        "ok": True, "escalation": True, "reason": reason, "id": tid,
        "instruksi": speech_policy.capture_instruction(speech_policy.ESCALATED, "text"),
    }


def has_ticket_for_call(call_id: str | None, tenant_id: str | None = None) -> bool:
    """True bila panggilan ini SUDAH punya tiket — guard anti-ganda lapis 2/3.

    Tiket per panggilan memang di-merge oleh `capture_request` (satu baris per
    call_id), jadi ini hanya pintasan murah sebelum menembak jaring. Z01:
    scope (tenant, call) supaya ID lokal yang bertabrakan lintas-tenant tidak
    dianggap tiket sendiri. AF-4 review 2026-10-28: `tenant_id` TIDAK pernah
    opsional secara semantik — tanpa argumen, scope = rantau otoritas penulis
    (`_tenant_of`: argumen > env TENANT_ID > "default"); baca tanpa filter
    tenant tidak ada lagi."""
    if not call_id or call_id == "unknown":
        return False
    scope = _tenant_of({"__tenant_id__": tenant_id})
    if not scope:
        return False
    try:
        from src.storage import _conn as _sconn

        sql = "SELECT 1 FROM tickets WHERE call_id=? AND tenant_id=?"
        params: list[Any] = [call_id, scope]
        with _sconn() as c:
            row = c.execute(sql, params).fetchone()
        return row is not None
    except Exception:
        return False
