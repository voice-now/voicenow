"""Booking — the offline selftest run by ``python -m src.booking --selftest``.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from src.parts.booking.availability import check_availability
from src.parts.booking.bookings import create_booking, escalate, find_bookings, update_booking
from src.parts.booking.profile import load_profile, missing_required_slots

# ----- selftest -----------------------------------------------------------------


def _selftest() -> int:
    db = f"/tmp/b2b06-booking-selftest-{os.getpid()}.db"
    os.environ["VOICE_AGENT_DB"] = db
    from src import storage as _storage

    _storage.DB_PATH = Path(db)
    _storage.init_db()  # tabel bookings ada sejak awal → assert "gate tak menulis" bisa bedakan 0 vs tak-ada-tabel

    villa = load_profile("villa")
    resto = load_profile("restaurant")
    assert villa["resource_noun"] == "villa" and resto["resource_noun"] == "meja"
    assert missing_required_slots(villa, {}) == ["nama", "tanggal", "pax"]
    assert missing_required_slots(resto, {"nama": "A", "tanggal": "Sabtu", "jam": "19.00", "pax": 4}) == []

    # check_availability villa: pax_filter + caveat jujur.
    r = check_availability({"tanggal": "15 Agustus", "pax": 2}, villa)
    assert r["ok"] and r["available"] and set(r["options"]) == {"Deluxe", "Private Pool Villa"}, r
    assert r["caveat"], "caveat harus disertakan"
    assert check_availability({"tanggal": "15 Agustus", "pax": 12}, villa)["available"] is False
    assert check_availability({"tanggal": "x"}, villa)["ok"] is False, "pax kosong harus gagal"

    # check_availability restaurant: hours stub.
    r = check_availability({"jam": "19.00"}, resto)
    assert r["ok"] and r["available"] is True, r
    r = check_availability({"jam": "23.00"}, resto)
    assert r["ok"] and r["available"] is False and "tutup" in r["reason"], r
    assert check_availability({"jam": "nanti malam"}, resto)["available"] is None

    # GATE: tanpa confirmed → tolak, TIDAK menulis DB.
    tok = _call_id("selftest-gate")
    full = {"nama": "Budi", "tanggal": "20 Agustus", "pax": 4, "vertical": "restaurant"}
    r = create_booking(dict(full, confirmed=True), resto)
    assert r["ok"] is False and "jam" in r["missing"] and r["missing"] == ["jam"], r
    r = create_booking(dict(full, jam="19.00"), resto)  # lengkap tapi belum confirmed
    assert r["ok"] is False and "belum lengkap/belum konfirmasi" in r["error"], r
    r = create_booking(dict(full, jam="19.00", pax=99, confirmed=True), resto)
    assert r["ok"] is False and any("pax" in m for m in r["missing"]), r
    assert _booking_rows(db) == 0, "gate harus tidak menulis DB"

    # Lolos gate → tersimpan + find round-trip + update.
    r = create_booking(dict(full, jam="19.00", area="outdoor", confirmed=True), resto)
    assert r["ok"] and r["id"] > 0 and r["resource_type"] == "restaurant", r
    found = find_bookings({"nama": "Budi", "vertical": "restaurant"}, resto)
    assert found["count"] == 1 and found["bookings"][0]["slots"]["jam"] == "19.00", found
    assert find_bookings({"nama": "Budi"}, villa)["count"] == 0, "cross-vertical bocor"

    r = update_booking({"id": r["id"], "pax": 6}, resto)
    assert r["ok"] and r["slots"]["pax"] == 6 and r["slots"]["jam"] == "19.00", r
    assert update_booking({"id": 999999, "pax": 1}, resto)["ok"] is False
    assert update_booking({"pax": 1}, resto)["ok"] is False, "tanpa id harus tolak"

    assert escalate({"reason": "minta staf"}, resto) == {
        "ok": True, "escalation": True, "reason": "minta staf",
    }
    _call_id_reset(tok)
    os.unlink(db)
    print("[booking] ALL ASSERTIONS PASSED")
    return 0


def _call_id(value: str):
    from src.call_context import call_id_var

    return call_id_var.set(value)


def _call_id_reset(tok) -> None:
    from src.call_context import call_id_var

    call_id_var.reset(tok)


def _booking_rows(db: str) -> int:
    import sqlite3

    conn = sqlite3.connect(db)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0])
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="B2B-06 booking engine (selftest).")
    p.add_argument("--selftest", action="store_true", help="assert offline, tanpa API")
    args = p.parse_args(argv)
    if args.selftest:
        return _selftest()
    p.print_help()
    return 1

