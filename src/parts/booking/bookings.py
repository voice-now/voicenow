"""Booking — the find/create/update/escalate verbs.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

from src.parts.booking.profile import slot_errors

def find_bookings(args: dict, profile: dict) -> dict:
    """Cari booking milik caller by nama/tanggal (maks 5), satu vertikal."""
    from src.storage import find_bookings as _find

    rows = _find(
        nama=args.get("nama"),
        tanggal=args.get("tanggal"),
        resource_type=profile["vertical"],
        limit=5,
    )
    return {"ok": True, "count": len(rows), "bookings": rows}


def create_booking(args: dict, profile: dict) -> dict:
    """GATE: butuh ``confirmed is True`` DAN semua slot required valid.
    Kalau tidak → tidak menulis DB, hanya lapor yang kurang."""
    missing, invalid = slot_errors(profile, args)
    if args.get("confirmed") is not True or missing or invalid:
        return {
            "ok": False,
            "error": "belum lengkap/belum konfirmasi",
            "missing": missing + invalid,
            "confirmed": args.get("confirmed"),
        }
    from src.call_context import call_id_var
    from src.storage import save_booking

    slots = {k: v for k, v in args.items() if k in (profile.get("slots") or {})}
    bid = save_booking(
        call_id=call_id_var.get() or "unknown",
        resource_type=profile["vertical"],
        slots=slots,
    )
    return {"ok": True, "id": bid, "resource_type": profile["vertical"], "slots": slots}


def update_booking(args: dict, profile: dict) -> dict:
    """Ubah booking by `id` (hasil find_bookings). Id salah → ok False."""
    from src.storage import update_booking as _update

    bid = args.get("id")
    if bid is None:
        return {
            "ok": False,
            "error": "id wajib — cari lewat find_bookings dulu",
            "missing": ["id"],
        }
    fields = {k: v for k, v in args.items() if k in (profile.get("slots") or {})}
    if not fields:
        return {"ok": False, "error": "tidak ada field yang diubah"}
    try:
        row = _update(int(bid), fields)
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, **row}


def escalate(args: dict, profile: dict) -> dict:
    """Pass-through lama — SSE emission tetap di orchestrator/pipeline."""
    return {"ok": True, "escalation": True, "reason": args.get("reason", "")}
