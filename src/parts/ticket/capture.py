"""Ticket engine — NR-16 "record as-is", merge gate and business-hours gate.

Part of ``src/ticket.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

from src import speech_policy
from src.capture_status import SAVED
from src.ticket import (  # shared namespace, loaded before this part
    _call_id_of,
    _forward,
    _nama_honorifik,
    _tenant_of,
    _unsaved,
)


# NR-16: isi yang dicatat dari ucapan penelepon — apa adanya, semua opsional
# kecuali `kebutuhan` (ringkasan permintaan).
_CAPTURE_FIELDS = ("kebutuhan", "nama", "tanggal", "jam", "pax", "catatan")


def capture_request(args: dict, profile: dict) -> dict:
    """NR-16 (keputusan owner 7 Okt): agen = penangkap panggilan di atas CRM, bukan CRM.

    Reservasi / booking / janji temu / meeting / pesanan / minta dihubungi dicatat
    APA ADANYA lalu diteruskan ke tim — tanpa slot wajib, tanpa gate konfirmasi,
    tanpa cek ketersediaan (agen tak punya data meja/kamar/jadwal). Uji WA 7 Okt:
    alur lama menanyakan "untuk berapa orang?" 4× dan salah membaca tanggal.
    Satu tiket per panggilan: detail susulan memperbarui tiket yang sama.
    """
    if not isinstance(args, dict):
        return {"ok": False, "error": "args required (dict)"}
    data = {k: args[k] for k in _CAPTURE_FIELDS if args.get(k) not in (None, "")}
    if _nama_honorifik(data.get("nama")):
        data.pop("nama")
    # R3-02/C2 (RUN3): pax bukan angka dari model TIDAK boleh masuk canonical
    # ("banyak"/"beberapa") — gate pax menyerahkan nilai non-angka ke
    # validasi tool, dan NR-16 tidak menolak tiket → jadi jumlah tamu palsu.
    # Kontrak domain yang sama dengan jawaban klarifikasi: integer positif
    # wajar; di luar itu = bukan fakta jumlah tamu → dibuang (catat tanpa pax).
    if "pax" in data:
        try:
            _pax_val = int(str(data["pax"]).strip())
        except (TypeError, ValueError, AttributeError):
            _pax_val = None
        # Clarification answers are plain positive integers up to the plan cap.
        if _pax_val is None or not (0 < _pax_val <= 99):
            data.pop("pax")
    data["kebutuhan"] = str(data.get("kebutuhan") or "").strip() or "permintaan penelepon"
    if any(len(str(value)) > 1000 for value in data.values()):
        # The host relay rejects values over 1000 characters. Do not say a
        # request was saved for staff if the relay cannot accept its fields.
        return _unsaved("permintaan_terlalu_panjang")
    outside = outside_hours_result(data)
    if outside:
        return outside
    call_id = _call_id_of(args)
    tenant = _tenant_of(args)
    from src.storage import _conn as _sconn, insert_call_ticket_if_absent, insert_ticket
    seen_id = None
    # R3-03: fase interaksi ditentukan DOMAIN (bukan model) — tiket baru =
    # "initial", merge/update ke tiket panggilan yang sama = "correction".
    phase = "initial"
    try:
        # Z01-R1: baca → merge → tulis bersyarat (CAS). Staf/revisi lain yang
        # menulis di antara baca dan tulis membuat UPDATE 0 baris → baca ulang:
        # status staf dihormati, revisi lain di-merge ulang, baris hilang = gagal.
        # ponytail: 3 putaran; konflik beruntun lebih dari itu = gagal jujur.
        for _ in range(3):
            row = None
            if call_id:
                # Z01: merge ter-scope (tenant, call) — ID lokal bertabrakan
                # antar-tenant tidak boleh merevisi tiket pihak lain (kontrak
                # NR-17 `upsert_call_ticket`). Putaran ulang membaca baris yang sama.
                sql = "SELECT id, slots_json, status FROM tickets WHERE call_id=? AND tenant_id=?"
                params: list[Any] = [call_id, tenant]
                if seen_id is not None:
                    sql += " AND id=?"
                    params.append(seen_id)
                with _sconn() as _c:
                    count = _c.execute("SELECT COUNT(*) FROM tickets WHERE call_id=? AND tenant_id=?",
                                       (call_id, tenant)).fetchone()[0]
                    if count > 1:
                        return _unsaved("tiket_panggilan_ambigu")
                    row = _c.execute(sql + " ORDER BY id DESC LIMIT 1", params).fetchone()
            if seen_id is not None and row is None:
                # Dihapus staf setelah dibaca — jangan dibuat ulang diam-diam.
                return _unsaved("tiket_hilang")
            if not row and not call_id:
                tid = insert_ticket(
                    vertical=profile["vertical"],
                    call_id=call_id,
                    slots_json=json.dumps(data, ensure_ascii=False),
                    tenant_id=tenant,
                )
                break
            if not row:
                # Z01-REVIEW03: capture PERTAMA bersamaan (tool model vs jaring akhir
                # panggilan) — buat atomik; bila pihak lain lebih dulu, merge ke
                # barisnya lewat CAS di putaran berikut (baris itu kini "dilihat":
                # bila dihapus staf sebelum merge → gagal jujur, tidak dihidupkan).
                tid, created = insert_call_ticket_if_absent(
                    tenant, call_id, profile["vertical"], json.dumps(data, ensure_ascii=False))
                if created:
                    break
                seen_id = tid
                continue
            seen_id = tid = int(row["id"])
            phase = "correction"  # tiket panggilan sudah ada — detail susulan/koreksi
            if str(row["status"] or "open") not in ("open", "escalated"):
                # Z01: tiket sudah diproses staf (confirmed/completed/cancelled)
                # — keputusan staf tidak ditulis ulang diam-diam; revisi lanjutan
                # atas tiket terkonfirmasi adalah keputusan bisnis terpisah.
                return _unsaved(f"tiket_status_{row['status']}")
            try:
                merged = _merge_capture(row["slots_json"], data)
            except _CaptureTooLong:
                # Relay accepts at most 1000 characters per slot. Report
                # failure instead of silently losing the new request.
                return _unsaved("permintaan_terlalu_panjang")
            if any(len(str(value)) > 1000 for value in merged.values()):
                return _unsaved("permintaan_terlalu_panjang")
            with _sconn() as _c:
                cur = _c.execute(
                    "UPDATE tickets SET slots_json=?, updated_at=CURRENT_TIMESTAMP "
                    "WHERE id=? AND tenant_id=? AND call_id=? AND status IS ? AND slots_json IS ? "
                    "AND (SELECT COUNT(*) FROM tickets WHERE tenant_id=? AND call_id=?)=1",
                    (json.dumps(merged, ensure_ascii=False), tid, tenant, call_id,
                     row["status"], row["slots_json"], tenant, call_id),
                )
                if cur.rowcount == 1:
                    from src.telemetry import queue_ticket_in_transaction
                    snapshot = dict(_c.execute('SELECT * FROM tickets WHERE id=? AND tenant_id=?',
                                               (tid, tenant)).fetchone())
                    queue_ticket_in_transaction(_c, tenant, {'call_id': call_id,
                        'vertical': snapshot['vertical'], 'status': snapshot['status'], 'slots': merged,
                        'notes': snapshot.get('notes'), 'escalation_reason': snapshot.get('escalation_reason'),
                        'ai_summary': snapshot.get('ai_summary')})
                _c.commit()
            if cur.rowcount == 1:
                data = merged
                break
        else:
            return _unsaved("konflik_revisi")
    except Exception as e:
        err = {"ok": False, "error": f"db_unavailable: {e}"}
        return {**_unsaved("db_unavailable"), **err} if seen_id is not None else err
    _forward(tid)
    return {
        "ok": True, "id": tid, "slots": data, "phase": phase,
        "instruksi": speech_policy.capture_instruction(SAVED, "text", data),
    }


class _CaptureTooLong(ValueError):
    """The request cannot be sent intact in the relay's slot limit."""


def _merge_capture(slots_json: str | None, data: dict) -> dict:
    try:
        merged = json.loads(slots_json or "{}")
    except Exception:
        merged = {}
    # Permintaan awal tak boleh tertimpa ucapan susulan ("ya, itu detailnya").
    old_need = str(merged.get("kebutuhan") or "").strip()
    new_need = data["kebutuhan"]
    merged.update(data)
    if old_need and new_need != "permintaan penelepon" and new_need not in old_need:
        # Z01: segmen yang sudah ada di catatan (mis. konteks permintaan
        # awal yang dibawa jaring) tidak diduplikasi — staf membaca
        # tambahan BARU saja, bukan pengulangan.
        add = " · ".join(
            seg for seg in new_need.split(" · ")
            if seg.strip() and seg.strip() not in old_need
        )
        if add:
            combined = f"{old_need} · {add}"
            if len(combined) > 1000:
                raise _CaptureTooLong()
            merged["kebutuhan"] = combined
        else:
            merged["kebutuhan"] = old_need
    elif old_need:
        merged["kebutuhan"] = old_need
    return merged


def outside_hours_result(data: dict) -> dict | None:
    """Handset UAT 20 Okt: jam kunjungan yang diminta di luar jam buka TERBIT
    tenant → tolak (tanpa tiket) supaya agen menjelaskan & menawarkan jam lain.

    Otoritas = policies.business_hours knowledge.yaml container tenant (dirender
    dari agent_config terbit). Hanya di container (env TENANT_ID): di host,
    knowledge.yaml adalah KB demo, bukan jam bisnis penelepon.
    # ponytail: jalur panggilan-web tenant di host tak dijaga (KB demo); upgrade =
    # teruskan jam buka tenant lewat contextvar seperti tenant_calendar_var.
    """
    if not os.environ.get("TENANT_ID") or not data.get("jam"):
        return None
    try:
        from src.prompts import knowledge
        from src.prompts.hours import requested_slot_status

        hours = str((knowledge.load_yaml().get("policies") or {}).get("business_hours") or "").strip()
        now = None
        if os.environ.get("NFX_NOW_ISO"):
            from datetime import datetime as _dt

            now = _dt.fromisoformat(os.environ["NFX_NOW_ISO"])
        if requested_slot_status(hours, data.get("tanggal"), str(data["jam"]), now=now) != "closed":
            return None
    except Exception as e:
        print(f"[ticket] cek jam buka gagal (dicatat seperti biasa): {e}", file=sys.stderr)
        return None
    when = f"{data.get('tanggal') or ''} {data['jam']}".strip()
    try:
        from src.prompts.tts import hours_to_speech

        spoken = hours_to_speech(hours)  # digit jam dibaca Omni "sepuluh nol"
    except Exception:
        spoken = hours
    return {
        "ok": False, "outside_hours": True, "error": "di_luar_jam_buka", "jam_buka": hours,
        # Pemilik 3 Nov 2026: tolak seperti staf reservasi profesional —
        # "Mohon maaf, kami buka …" lalu tawarkan waktu lain; natural, tidak kaku.
        "instruksi": f"Waktu yang diminta ({when}) di luar jam buka ({spoken}). JANGAN bilang sudah "
                     "dicatat atau diteruskan. Jawab singkat dan sopan seperti staf reservasi, nada ramah: "
                     f"\"Mohon maaf, kami buka {spoken}.\" lalu tawarkan waktu lain di dalam jam "
                     "buka; bila penelepon memilih waktu baru, panggil create_ticket lagi dengan waktu itu.",
    }
