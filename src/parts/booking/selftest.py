"""Booking — the offline selftest run by ``python -m src.booking --selftest``.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

import argparse
import os
import shutil
import tempfile
from pathlib import Path

from src.parts.booking.availability import check_availability
from src.parts.booking.bookings import create_booking, escalate, find_bookings, update_booking
from src.parts.booking.profile import load_profile, missing_required_slots

# ----- selftest -----------------------------------------------------------------

# Fixture KB deterministik untuk selftest. `data/knowledge.yaml` gitignored, jadi
# clone bersih tidak punya KB demo; tanpa file itu load_yaml() mengembalikan
# empty_kb() → _availability_pax memakai opsi profil untuk SEMUA pax, sehingga
# assert pax 12 ("tidak ada kamar") di bawah gagal. Bind fixture ini sementara
# supaya hasilnya identik di clone bersih maupun setup live, tanpa menyentuh
# data/ milik repo.
_SELFTEST_KB = """\
identity:
  name: Booking Selftest
  agent_name: Selftest
  language: auto
  verbosity: seimbang
offerings:
  - id: deluxe
    name: Deluxe
    pax: 2
    price: 750000
    unit: night
  - id: private-pool-villa
    name: Private Pool Villa
    pax: 4
    price: 1500000
    unit: night
policies:
  checkin: Check-in from 14:00
  checkout: Check-out before 12:00
faq:
  - q: What time is check-in?
    a: Check-in starts at 14:00.
"""


def _selftest() -> int:
    from src import storage as _storage
    from src.prompts import knowledge as _knowledge

    db = f"/tmp/b2b06-booking-selftest-{os.getpid()}.db"
    tmpdir = tempfile.mkdtemp(prefix="b2b06-booking-selftest-")
    kb_path = Path(tmpdir) / "knowledge.yaml"
    saved_env = {
        name: os.environ.get(name) for name in ("VOICE_AGENT_DB", "DEMO_KNOWLEDGE_PATH")
    }
    saved_db_path = _storage.DB_PATH
    saved_kb_path = _knowledge.DEFAULT_PATH
    call_id_token = _call_id("selftest-gate")
    try:
        kb_path.write_text(_SELFTEST_KB, encoding="utf-8")
        os.environ["VOICE_AGENT_DB"] = db
        os.environ["DEMO_KNOWLEDGE_PATH"] = str(kb_path)
        _knowledge.DEFAULT_PATH = kb_path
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
        print("[booking] ALL ASSERTIONS PASSED")
        return 0
    finally:
        _call_id_reset(call_id_token)
        _knowledge.DEFAULT_PATH = saved_kb_path
        _storage.DB_PATH = saved_db_path
        for name, value in saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        Path(db).unlink(missing_ok=True)
        shutil.rmtree(tmpdir, ignore_errors=True)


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

