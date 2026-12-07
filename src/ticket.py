"""PR-1: Generic ticket engine. Schema driven by profile (vertical)."""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

from src import speech_policy  # B1: satu pemilik ucapan status capture
from src.capture_status import NOT_SAVED, SAVED

# FX-03: nama yang hanya berisi sapaan = nama belum ada (call_1790692998:
# model dipaksa create_ticket tanpa data lalu mengarang "Kak"/"Kak Rina").
_HONORIFIK_ONLY = frozenset({"kak", "pak", "bu", "mas", "mbak", "bang", "om", "sist"})


def _nama_honorifik(nama) -> bool:
    if nama is None:
        return False
    return str(nama).strip().strip(".,!? ").casefold() in _HONORIFIK_ONLY


def check_availability(args: dict, profile: dict) -> dict:
    """Dispatch by profile.availability.mode. Returns {"ok": bool, ...}."""
    if not isinstance(args, dict):
        return {"ok": False, "error": "args required (dict)"}
    mode = (profile.get("availability") or {}).get("mode")
    if mode == "pax_filter":
        from src.booking import check_availability as _booking_check

        return _booking_check(args, profile)
    if mode == "gcal_freebusy":
        from src.booking import check_availability as _booking_check

        return _booking_check(args, profile)
    # BT-01: mode per-vertical baru — restaurant per jam & vertical support
    # tanpa kalender (retail/logistik).
    if mode in ("hours_stub", "none"):
        from src.booking import check_availability as _booking_check

        return _booking_check(args, profile)
    return {"ok": False, "error": f"unknown availability mode: {mode!r}"}


def find_tickets(args: dict, profile: dict) -> dict:
    """Search tickets by slot filters. Returns {"ok": bool, "tickets": [...]}."""
    if not isinstance(args, dict):
        return {"ok": False, "error": "args required (dict)"}
    from src.storage import find_tickets as _storage_find
    try:
        rows = _storage_find(
            vertical=profile["vertical"],
            filters={key: value for key, value in args.items() if not key.startswith("_")},
            limit=5,
            tenant_id=_tenant_of(args),
        )
    except Exception as e:
        return {"ok": False, "error": f"db_unavailable: {e}"}
    return {"ok": True, "tickets": rows}


def create_ticket(args: dict, profile: dict) -> dict:
    """Validate slots + confirmed gate + insert. Never raise.

    Confirmed gate is checked AFTER slot validation so callers that haven't
    confirmed yet still get a clear "missing slot" message (Task 4 brief fix).
    """
    if not isinstance(args, dict):
        return {"ok": False, "error": "args required (dict)"}
    from src.booking import slot_errors
    from src.storage import insert_ticket

    state = {
        k: v for k, v in args.items()
        if k in (profile.get("slots") or {})
    }
    _nama_val = state.get("nama") or args.get("nama")
    if _nama_honorifik(_nama_val):
        return {"ok": False, "invalid": [f"nama={_nama_val} (sebutkan nama pemesan, bukan sapaan)"]}
    missing, invalid = slot_errors(profile, state)
    if missing:
        return {"ok": False, "missing": missing}
    if invalid:
        return {"ok": False, "invalid": invalid}

    if not args.get("confirmed"):
        return {"ok": False, "error": "belum konfirmasi caller"}

    tenant = _tenant_of(args)
    call_id = args.get("_call_id") or args.get("__call_id__")
    try:
        from src.call_context import call_id_var as _cvar

        if not call_id or call_id == "unknown":
            call_id = _cvar.get()
    except Exception:
        pass
    if call_id and call_id != "unknown":
        nama = state.get("nama") or args.get("nama")
        tanggal = state.get("tanggal") or args.get("tanggal")
        try:
            import datetime as _dt

            from src.storage import _ticket_write_txn

            # Serialize the staff-finality check, duplicate lookup and insert.
            # Without a trusted source event we cannot tell a retry from a new
            # request after a final decision, so neither is reported as saved.
            with _ticket_write_txn() as _c:
                final = _c.execute(
                    "SELECT 1 FROM tickets WHERE call_id=? AND tenant_id=? "
                    "AND COALESCE(status,'open') NOT IN ('open','escalated') LIMIT 1",
                    (call_id, tenant),
                ).fetchone()
                if final:
                    return {"ok": False, "error": "final_ticket_requires_identified_event"}
                if nama and tanggal:
                    rows = _c.execute(
                        "SELECT id, slots_json, created_at FROM tickets WHERE call_id=? AND tenant_id=? AND datetime(created_at) >= datetime('now','-60 seconds') ORDER BY id DESC LIMIT 10",
                        (call_id, tenant),
                    ).fetchall()
                    for _r in rows:
                        try:
                            _slots = json.loads(_r["slots_json"] or "{}")
                        except Exception:
                            continue
                        if str(_slots.get("nama") or "") != str(nama):
                            continue
                        if str(_slots.get("tanggal") or "") != str(tanggal):
                            continue
                        return {"ok": True, "id": int(_r["id"]), "slots": _slots}
                    rows2 = _c.execute(
                        "SELECT id, nama, tanggal, created_at FROM reservations WHERE call_id=? AND tenant_id=? ORDER BY id DESC LIMIT 10",
                        (call_id, tenant),
                    ).fetchall()
                    now_local = _dt.datetime.now()
                    for _r in rows2:
                        if str(_r["nama"] or "") != str(nama):
                            continue
                        if str(_r["tanggal"] or "") != str(tanggal):
                            continue
                        _cat = _r["created_at"]
                        try:
                            if isinstance(_cat, str):
                                try:
                                    _ct = _dt.datetime.fromisoformat(_cat.replace("Z", ""))
                                except Exception:
                                    _ct = _dt.datetime.strptime(_cat, "%Y-%m-%d %H:%M:%S")
                            else:
                                _ct = _cat
                            if abs((now_local - _ct).total_seconds()) <= 60:
                                # Reservation IDs and ticket IDs are independent.
                                # Returning a reservation ID as a ticket ID could
                                # address an unrelated ticket in the dashboard.
                                return {"ok": False, "error": "legacy_reservation_already_exists"}
                        except Exception:
                            continue
                cursor = _c.execute(
                    "INSERT INTO tickets (vertical, call_id, slots_json, status, tenant_id) VALUES (?, ?, ?, 'open', ?)",
                    (profile['vertical'], call_id, json.dumps(state, ensure_ascii=False), tenant),
                )
                return {"ok": True, "id": int(cursor.lastrowid), "slots": state}
        except Exception as e:
            return {"ok": False, "error": f"db_unavailable: {e}"}

    try:
        tid = insert_ticket(
            vertical=profile["vertical"],
            call_id=call_id,
            slots_json=json.dumps(state, ensure_ascii=False),
            tenant_id=tenant,
        )
    except Exception as e:
        return {"ok": False, "error": f"db_unavailable: {e}"}
    return {"ok": True, "id": tid, "slots": state}


def update_ticket(args: dict, profile: dict) -> dict:
    """Update writable slots. Reject non-writable fields."""
    from src.storage import _ticket_write_txn

    if not isinstance(args, dict):
        return {"ok": False, "error": "args required (dict)"}

    ticket_id = args.get("id")
    if not ticket_id or not isinstance(ticket_id, int):
        return {"ok": False, "error": "id required (int)"}

    tenant = _tenant_of(args)
    call_id = args.get('_call_id') or args.get('__call_id__')
    with _ticket_write_txn() as conn:
        existing = conn.execute("SELECT * FROM tickets WHERE id=? AND tenant_id=?", (ticket_id, tenant)).fetchone()
        if not existing:
            return {"ok": False, "error": f"ticket not found: {ticket_id}"}
        if existing["vertical"] != profile["vertical"]:
            return {"ok": False, "error": "vertical mismatch"}
        # Agent edits must be bound to its own call and cannot revise a staff
        # decision. Dashboard staff edits have no internal call id.
        if call_id and (existing['call_id'] != call_id or
                        str(existing['status'] or 'open') not in ('open', 'escalated')):
            return _unsaved('ticket_call_or_status_mismatch')
        slots = json.loads(existing["slots_json"])
        slots_spec = profile.get("slots") or {}
        for key, value in args.items():
            if key in ('id', '_tenant_id', '__tenant_id__', '_call_id', '__call_id__'):
                continue
            if key not in slots_spec:
                if slots.get(key) == value:
                    continue
                return {"ok": False, "error": f"unknown slot: {key}"}
            if not slots_spec[key].get("writable", False):
                if slots.get(key) == value:
                    continue
                return {"ok": False, "error": f"slot not writable: {key}"}
            slots[key] = value
        cur = conn.execute("UPDATE tickets SET slots_json=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND tenant_id=?",
                           (json.dumps(slots, ensure_ascii=False), ticket_id, tenant))
        if cur.rowcount != 1:
            return {"ok": False, "error": "update failed"}
        # R3-03: update_ticket selalu fase koreksi (tiket sudah ada by definition).
        return {"ok": True, "id": ticket_id, "slots": slots, "phase": "correction"}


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


# Z01-R2: revisi atas tiket yang SUDAH ada gagal tersimpan (status staf, konflik,
# baris hilang, DB). Jaring lapis 3 tidak akan mengulang (tiket sudah ada), jadi
# penelepon tidak boleh dibiarkan percaya tambahan itu dicatat/diteruskan.
# B1: instruksi "belum tersimpan" = kebijakan bersama (text channel).
UNSAVED_INSTRUKSI = speech_policy.capture_instruction(NOT_SAVED, "text")


def _unsaved(error: str) -> dict:
    return {"ok": False, "error": error, "tidak_tersimpan": True, "instruksi": UNSAVED_INSTRUKSI}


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


# ---------------------------------------------------------------------------
# HUM-03 lapis 3 — detektor NIAT PERMINTAAN deterministik per vertikal
# ---------------------------------------------------------------------------
# Sumber: playbook §6.3 sprint "WA Natural" (kolom "Jenis permintaan di telepon").
# Sengaja HANYA bentuk permintaan — pertanyaan info murni (menu/harga/jam/lokasi/
# fasilitas) TIDAK boleh memicu tiket ("penelepon info saja jangan disodori
# reservasi"). Dipakai jaring akhir panggilan (src/pipeline/core.py `stop()`).
_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "restaurant": (
        "reservasi", "reservation", "booking", "book a table", "book table",
        "pesan meja", "pesan tempat", "meja untuk", "table for",
        "rombongan", "group booking", "acara", "event", "ulang tahun",
        "takeaway", "take away", "bungkus", "dibungkus", "mau pesan", "pesan makanan",
        "order makanan", "mau order", "mau delivery", "delivery ke", "antar ke", "kirim ke",
        "bisa delivery", "bisa antar", "bisa kirim", "catering",
    ),
    "villa": (
        "reservasi", "reservation", "booking", "book", "pesan kamar", "pesan villa",
        "mau inap", "menginap", "inap", "sewa villa", "sewa kamar", "stay",
        "check in", "check-in", "cekin", "kamar untuk", "room for", "room booking",
        "nights", "malam menginap", "antar jemput", "jemput bandara", "airport pickup",
    ),
    "clinic": (
        "janji", "janji temu", "appointment", "periksa", "pemeriksaan", "treatment",
        "terapis", "therapist", "dokter", "jadwal dokter", "booking", "reservasi",
        "mau konsultasi", "konsultasi", "spa", "massage", "pijat", "buat jadwal", "atur jadwal",
    ),
    "retail": (
        "pesanan", "pesan barang", "pesan satu", "mau pesan", "mau order", "order barang",
        "beli", "pembelian", "retur", "tukar barang", "penukaran", "komplain", "keluhan",
        "minta dikirim", "kirim barang", "kirim ke", "delivery ke",
    ),
    "properti": (
        "survei", "survey", "viewing", "lihat unit", "mau lihat", "kunjungan",
        "jadwal kunjungan", "atur kunjungan", "unit", "rumah", "apartemen", "ruko",
        "mau sewa", "mau beli", "inspection",
    ),
    "logistik": (
        "resi", "nomor resi", "kiriman", "paket", "lacak", "tracking", "track",
        "cek paket", "cek kiriman", "telat", "terlambat", "rusak", "hilang",
        "ubah alamat", "ganti alamat", "komplain", "keluhan", "pickup", "jemput paket",
        "mau kirim", "kirim paket",
    ),
    "sales_meeting": (
        "meeting", "demo", "presentasi", "jadwal meeting", "atur meeting", "mau diskusi",
        "diskusi", "konsultasi produk", "appointment", "schedule a call", "bicara dengan sales",
    ),
    "voice_now": (
        "meeting", "demo", "presentasi", "mau diskusi", "diskusi", "konsultasi produk",
        "schedule a call", "bicara dengan sales", "berlangganan", "langganan",
    ),
}
# Berlaku untuk SEMUA vertikal (permintaan generik yang tak bergantung jenis bisnis).
_GENERIC_INTENT: tuple[str, ...] = (
    "minta dihubungi", "bisa dihubungi", "hubungi kembali", "hubungi saya", "dihubungi",
    "ditelepon", "telepon kembali", "telepon saya", "call me back", "get back to me",
    "bicara dengan staf", "bicara dengan tim", "minta sambung", "minta bicara",
    "titip pesan", "titip", "keluhan", "komplain", "permintaan", "complain",
    # Handset UAT 21 Okt: "pesanan salah, kecewa" lolos tanpa tiket — keluhan tanpa
    # kata "komplain/keluhan" tetap untuk ditindaklanjuti staf. "salah" sendirian
    # sengaja tidak masuk ("salah sambung" bukan keluhan).
    "kecewa", "mengecewakan", "pesanan salah", "pesanannya salah", "pesanan saya salah",
    "salah pesanan", "salah kirim", "complaint", "disappointed", "wrong order",
)

_INTENT_RE: dict[str, re.Pattern] = {
    v: re.compile(r"\b(?:" + "|".join(re.escape(k) for k in kws) + r")\b")
    for v, kws in _INTENT_KEYWORDS.items()
}
_GENERIC_INTENT_RE = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in _GENERIC_INTENT) + r")\b")

# Explicit requests for a human must survive the information-question filter
# (e.g. "Apakah saya bisa bicara dengan manusia?"). Keep this narrow: a
# general question about whether staff are human is not a request to hand off.
_HUMAN_REQUEST_RE = re.compile(
    r"\b(?:ingin|mau|boleh|bisa|minta|pengen)\s+(?:berbicara|bicara|ngobrol|"
    r"terhubung|disambung)(?:\s+(?:dengan|ke|sama))?\s+(?:staf|petugas|tim|manusia|orang)\b"
    r"|\b(?:want to|need to|would like to|can i|could i|may i)\s+(?:speak|talk)\s+"
    r"(?:to|with)\s+(?:(?:a|an|the)\s+)?(?:human|person|staff|agent)\b"
)
_HUMAN_NEGATION_RE = re.compile(r"\b(?:tidak|tak|bukan|jangan|nggak|enggan|not|never|don't|dont)\b")

# HUM-08R (bukti putaran-4, clinic_02): "harga pijat Bali berapa?" kena kata
# kunci vertikal "pijat" → lapis 3 menicket PERTANYAAN info. Pertanyaan info
# murni (harga/jam/lokasi/menu) dijawab, bukan dicatat (§6.2) — kecuali ada
# kata kerja tindakan di kalimat yang sama ("pesan pijat", "booking massage").
_INFO_QUESTION_RE = re.compile(
    r"\b(berapa|apakah|jam buka|buka jam|sampai jam|tutup hari|di ?mana|"
    r"lokasi|alamat|apa saja|ada nggak|ada tidak|how much|what time|"
    r"where is|where are|do you (?:have|serve)|is there|are there)\b"
)
_INFO_QUESTION_EXEMPT_RE = re.compile(
    r"\b(reservasi|reservation|booking|book\s|pesan|order|atur|buat janji|"
    r"buat jadwal|janji|appointment|inap|menginap|kirim|delivery|antar|"
    r"retur|tukar|komplain|keluhan|survei|survey|kunjungan|lihat unit|"
    r"hubungi|dihubungi|titip|jemput|kecewa|mengecewakan|pesanan(?:nya| saya)? salah|"
    r"salah (?:pesanan|kirim)|complaint|disappointed|wrong order)\b"
)


def detect_caller_intent(text: str, vertical: str | None = None) -> str | None:
    """Kata kunci niat permintaan yang cocok di satu giliran penelepon (None bila info murni).

    `vertical` tak dikenal/None → semua tabel vertikal ikut dipindai (jalur demo /
    panggilan tanpa pin). Return kata kunci pemicu — dipakai untuk ringkasan
    deterministik & telemetri, bukan untuk keputusan bisnis lain.
    """
    low = (text or "").casefold()
    if not low.strip():
        return None
    human = _HUMAN_REQUEST_RE.search(low)
    if human and not _HUMAN_NEGATION_RE.search(low[:human.start()]):
        return human.group(0)
    if human:
        return None
    if _INFO_QUESTION_RE.search(low) and not _INFO_QUESTION_EXEMPT_RE.search(low):
        return None  # pertanyaan info murni — dijawab, bukan dicatat (HUM-08R)
    pats = [_INTENT_RE[vertical]] if vertical in _INTENT_RE else list(_INTENT_RE.values())
    pats.append(_GENERIC_INTENT_RE)
    for pat in pats:
        m = pat.search(low)
        if m:
            return m.group(0)
    return None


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
