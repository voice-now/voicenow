"""Command-line entry points: --selftest, --selftest-bookings, --list, --dump-calls.

`python -m src.storage` still reaches `main` through src/storage/__main__.py.
Formerly part of src/storage.py (T-11 / B2B-06 / WA-TIME).
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime

from .calls import end_call, start_call
from .connections import _connect
from .reservations import (
    find_bookings,
    list_reservations,
    save_booking,
    save_reservation,
    update_booking,
)


def _selftest() -> int:
    """Simulasi satu percakapan lengkap sampai booking tersimpan (reservations
    + bookings/B2B-06), lalu verifikasi round-trip baca."""
    call_id = f"selftest-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    print(f"[selftest] call_id={call_id}")

    # 1. start_call
    start_call(call_id, caller="+6281234567890")
    print("[selftest] start_call OK")

    # 2. save_reservation dengan tanggal APA ADANYA (dari kalimat LLM).
    rid = save_reservation(
        call_id,
        nama="Ibu Sari",
        tanggal="tanggal 15 Agustus",
        malam=3,
        pax=2,
        catatan="antar-jemput bandara",
    )
    print(f"[selftest] save_reservation id={rid}")

    # 3. end_call
    end_call(call_id, turns=4, e2e_median_ms=5800)
    print("[selftest] end_call OK")

    # 4. verifikasi list
    rows = list_reservations(limit=5)
    print(f"[selftest] list_reservations -> {len(rows)} baris")
    for r in rows:
        print(f"  - id={r['id']} nama={r['nama']!r} tanggal={r['tanggal']!r} pax={r['pax']}")

    # Assert: minimal 1 baris, field nama/tanggal/pax terisi
    if not rows:
        print("FAIL: tidak ada baris tersimpan")
        return 1
    top = rows[0]
    if not (top["nama"] and top["tanggal"] and top["pax"]):
        print(f"FAIL: field nama/tanggal/pax kosong: {top}")
        return 2

    # Assert: tanggal APA ADANYA (bukan diformat DATE)
    if "tanggal 15 Agustus" not in str(top["tanggal"]):
        print(f"FAIL: tanggal tidak sesuai ucapan: {top['tanggal']!r}")
        return 3

    print("PASS")
    return 0


def _selftest_bookings() -> int:
    """B2B-06 — round-trip tabel bookings generik (2 vertikal)."""
    call_id = f"selftest-bkg-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    vid = save_booking(call_id, "villa", {"nama": "Budi", "tanggal": "20 Agustus", "pax": 2})
    rid = save_booking(call_id, "restaurant", {"nama": "Budi", "tanggal": "Sabtu", "jam": "19.00", "pax": 4})
    print(f"[selftest] save_booking villa id={vid}, restaurant id={rid}")

    found = find_bookings(nama="Budi", resource_type="villa")
    assert any(r["id"] == vid and r["slots"]["pax"] == 2 for r in found), found

    row = update_booking(vid, {"pax": 4})
    assert row["slots"]["pax"] == 4 and row["slots"]["tanggal"] == "20 Agustus", row

    try:
        update_booking(999999, {"pax": 1})
        print("FAIL: update_booking id salah harus raise")
        return 1
    except ValueError:
        pass

    assert find_bookings(nama="Budi", resource_type="restaurant")[0]["slots"]["jam"] == "19.00"
    print("PASS")
    return 0


def _list() -> int:
    rows = list_reservations(limit=20)
    if not rows:
        print("(kosong)")
        return 0
    print(f"{'id':>4} {'call_id':<24} {'nama':<20} {'tanggal':<30} {'pax':>3} {'status':<10}")
    for r in rows:
        print(
            f"{r['id']:>4} {r['call_id']:<24} "
            f"{(r['nama'] or '?'):<20} "
            f"{(r['tanggal'] or '?'):<30} "
            f"{r['pax'] if r['pax'] is not None else '-':>3} "
            f"{r['status'] or '-':<10}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="T-11 storage (selftest/list/dump-calls).")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--selftest", action="store_true", help="jalankan simulasi + assert")
    g.add_argument("--selftest-bookings", action="store_true", help="B2B-06 round-trip tabel bookings")
    g.add_argument("--list", action="store_true", help="tampilkan reservasi tersimpan")
    g.add_argument("--dump-calls", metavar="TENANT_UUID",
                   help="WA-TIME: cetak JSON baris calls milik satu tenant (read-only; "
                        "dipanggil host_ops.read_calls di dalam container)")
    args = p.parse_args(argv)
    if args.selftest:
        return _selftest()
    if args.selftest_bookings:
        return _selftest_bookings()
    if args.list:
        return _list()
    if args.dump_calls:
        return _dump_calls_cli(args.dump_calls)
    p.print_help()
    return 1


_DUMP_CALLS_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _dump_calls_cli(tenant_id: str) -> int:
    """WA-TIME (3 Nov): cetak SATU baris JSON berisi baris `calls` milik
    tenant (read-only via query_only). Pemanggil = host_ops.read_calls dari
    host lewat docker exec allowlist; UUID tenant dijaga di sini DAN di host.
    Tanpa isi percakapan — baris calls memang hanya metrik."""
    if not _DUMP_CALLS_UUID_RE.match(tenant_id or ""):
        print("[storage] dump-calls: tenant bukan UUID", file=sys.stderr)
        return 2
    conn = _connect()
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = 1")
    try:
        rows = conn.execute(
            # LF-077: newest 800 rows only — one exec output is capped at 256 KB on the
            # host side; an unbounded dump made /api/calls/sync fail permanently past
            # ~1000 calls. Older rows already reached the host through the relay outbox.
            # Caller capped at 64 chars: worst-case 800 rows stay well under the 256 KB cap.
            "SELECT call_id, started_at, ended_at, substr(caller, 1, 64) AS caller, turns, e2e_median_ms, tenant_id "
            "FROM calls WHERE tenant_id = ? ORDER BY started_at DESC LIMIT 800",
            (tenant_id,),
        ).fetchall()
    finally:
        conn.close()
    print(json.dumps([dict(r) for r in rows], ensure_ascii=False))
    return 0
