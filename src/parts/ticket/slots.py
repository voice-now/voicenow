"""Ticket engine — availability, search, create and update of typed tickets.

Part of ``src/ticket.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import json

from src.ticket import (  # shared namespace, loaded before this part
    _nama_honorifik,
    _tenant_of,
    _unsaved,
)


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
