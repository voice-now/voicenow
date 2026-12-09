"""Domain CALLS (metering panggilan) — D4/C4 VOICE-REFACTOR-FOLLOWUP-20261107.

Dipisahkan dari facade src/storage.py: catat mulai/akhir panggilan, upsert
record, daftar/detail, dan rekap analytics. SQL dipindah utuh — batas
transaksi dan helper privat facade (_connect/_ensure_tenant_id/init_db)
diakses lazy saat panggilan (bukan saat import) agar tidak ada cycle import.
Facade menyimpan re-export alias (compat pemanggil lama).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from typing import Any

# C4 (RUN3): boundary koneksi/transaksi dipakai LANGSUNG dari pemiliknya —
# tanpa lagi memanggil helper privat facade lewat import lazy. init_db
# (schema/migration) tetap publik milik facade; diakses lazy agar bebas
# cycle import saat modul dimuat.
from src.storage import connections as _dbc


def _init_db() -> None:
    from src.storage import init_db as _facade_init_db

    _facade_init_db()

def start_call(call_id: str, caller: str | None = None, tenant_id: str = "default", entry_context: str | None = None, started_at: str | None = None) -> None:
    """Catat permulaan panggilan. Idempotent pada call_id yang sudah ada.

    FUN-01: entry_context = enum titik masuk demo; None utk jalur non-demo."""
    _init_db()
    conn = _dbc._connect()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO calls(call_id, started_at, caller, tenant_id, entry_context) VALUES (?, ?, ?, ?, ?)",
            # LF-076: offset-aware UTC — a naive container clock string was read as the
            # viewer's local time by the dashboard (calls shifted by the zone offset).
            (call_id, started_at or datetime.now(timezone.utc).isoformat(), caller or "", tenant_id, entry_context),
        )
        conn.commit()
    finally:
        conn.close()


def end_call(call_id: str, turns: int = 0, e2e_median_ms: int | None = None, ended_at: str | None = None) -> None:
    """Catat akhir panggilan + ringkasan metrik."""
    _init_db()
    conn = _dbc._connect()
    try:
        conn.execute(
            "UPDATE calls SET ended_at = ?, turns = ?, e2e_median_ms = ? WHERE call_id = ?",
            (ended_at or datetime.now(timezone.utc).isoformat(), turns, e2e_median_ms, call_id),
        )
        conn.commit()
        # MT-12: fire-and-forget metering (never blocks call path)
        if os.environ.get("TELEMETRY_ENABLED") == "1":
            try:
                cur = conn.execute(
                    "SELECT call_id, tenant_id, started_at, ended_at, caller, turns, e2e_median_ms "
                    "FROM calls WHERE call_id = ?", (call_id,))
                row = cur.fetchone()
                if row and row["started_at"] and row["ended_at"]:
                    try:
                        s = datetime.fromisoformat(row["started_at"])
                        e = datetime.fromisoformat(row["ended_at"])
                        secs = max(0, int((e - s).total_seconds()))
                    except Exception:
                        secs = 0
                    # import inside to avoid cycle at module load; stdlib-only
                    import src.telemetry as _tel  # noqa: WPS433

                    try:
                        _tel.report_usage(call_id, secs)
                    except Exception:
                        pass
                    # WA-TIME (3 Nov): relay baris calls → host supaya halaman
                    # Calls/analytics dashboard pemilik melihat panggilan WA.
                    try:
                        _tel.report_call(dict(row))
                    except Exception:
                        pass
            except Exception:
                pass
    finally:
        conn.close()


def _maybe_first_call(conn: Any, tenant_id: str, call_id: str, started_at: str, ended_at: str, turns: int) -> None:
    """POSTHOG-01: panggilan WA selesai (≥1 giliran) paling awal milik tenant → event sekali.

    Replay baris yang sudah selesai tidak memicu ulang. Batas: replika host baru
    lengkap sejak relay WA-TIME (3 Nov 2026); tenant lama tanpa riwayat relay
    dapat tercatat pada panggilan relay pertamanya.
    """
    try:
        first = conn.execute(
            "SELECT call_id FROM calls WHERE tenant_id = ? AND ended_at IS NOT NULL AND turns > 0 "
            "ORDER BY started_at, call_id LIMIT 1", (tenant_id,)).fetchone()
        if not first or first["call_id"] != call_id:
            return
        # Product analytics is a hosted-deployment concern; the open-source core
        # stores the first-call marker and leaves event export to the operator.
    except Exception:
        pass


def upsert_call_record(
    tenant_id: str,
    call_id: str,
    started_at: str,
    ended_at: str | None = None,
    caller: str | None = None,
    turns: int | None = None,
    e2e_median_ms: int | None = None,
) -> bool:
    """WA-TIME (3 Nov): replika baca `calls` di host dari container tenant.

    Container = sumber kebenaran (menulis di start/end_call); host SQLite
    dibaca dashboard (/api/calls, analytics). Idempoten by call_id: replay
    relay/sinkron tidak menduplikasi; started_at tidak pernah ditimpa.
    Return True bila baris tertulis. Pemanggil (endpoint /control/v1/calls
    dan /api/calls/sync) WAJIB sudah memvalidasi tenant↔sumber."""
    _init_db()
    if not call_id or not str(call_id).strip() or not started_at:
        return False
    conn = _dbc._connect()
    try:
        row = conn.execute("SELECT tenant_id, ended_at FROM calls WHERE call_id = ?", (call_id,)).fetchone()
        if row is not None and row["tenant_id"] != tenant_id:
            # call_id sudah tercatat milik tenant lain — tolak, jangan gabung
            # (isolasi kepemilikan; endpoint memetakan ini ke 409).
            raise ValueError(f"call_id {call_id} milik tenant lain")
        conn.execute(
            "INSERT INTO calls(call_id, started_at, ended_at, caller, turns, e2e_median_ms, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(call_id) DO UPDATE SET ended_at = excluded.ended_at, "
            "turns = excluded.turns, e2e_median_ms = excluded.e2e_median_ms, caller = excluded.caller",
            (call_id, started_at, ended_at, caller or "", int(turns or 0), e2e_median_ms, tenant_id),
        )
        conn.commit()
        if ended_at and int(turns or 0) > 0 and not (row is not None and row["ended_at"]):
            _maybe_first_call(conn, tenant_id, call_id, started_at, ended_at, int(turns or 0))
        return True
    finally:
        conn.close()


def list_calls(limit: int = 20, tenant_id: str | None = None) -> list[dict]:
    """Read calls with optional tenant_id filter."""
    sql = "SELECT call_id, started_at, ended_at, caller, turns, e2e_median_ms, tenant_id FROM calls WHERE 1=1"
    params: list = []
    if tenant_id is not None:
        sql += " AND tenant_id = ?"
        params.append(tenant_id)
    sql += " ORDER BY started_at DESC LIMIT ?"
    params.append(limit)
    with _dbc._conn() as c:
        rows = c.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def get_call(call_id: str) -> dict | None:
    """Read satu call by id (INT-06)."""
    with _dbc._conn() as c:
        row = c.execute(
            "SELECT call_id, started_at, ended_at, caller, turns, e2e_median_ms, tenant_id "
            "FROM calls WHERE call_id = ?",
            (call_id,),
        ).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["result"] = (
            "reservasi"
            if c.execute("SELECT 1 FROM reservations WHERE call_id=? AND tenant_id=? "
                         "UNION ALL SELECT 1 FROM tickets WHERE call_id=? AND tenant_id=? LIMIT 1",
                         (call_id, out['tenant_id'], call_id, out['tenant_id'])).fetchone()
            else "terjawab" if (out.get("turns") or 0) > 0 else "tidak_terjawab"
        )
    return out


def list_calls_page(
    tenant_id: str,
    limit: int = 20,
    offset: int = 0,
    result: str = "all",
) -> dict:
    """Read calls berhalaman + flag reservasi (INT-06).

    result: all | reservasi | terjawab | tidak_terjawab
    Return {"items": [...], "total": n} — item punya has_reservation.
    ISSUE-02: flag/filter 'reservasi' mencakup tiket booking (voice menulis
    tickets) — konsisten dengan /api/reservations yang memproyeksikan tiket.
    """
    having = ""
    if result == "reservasi":
        # ISSUE-02: tiket booking juga dihitung (voice menulis tickets).
        having = (" AND (EXISTS(SELECT 1 FROM reservations r WHERE r.call_id=c.call_id AND r.tenant_id=c.tenant_id)"
                  " OR EXISTS(SELECT 1 FROM tickets t WHERE t.call_id=c.call_id AND t.tenant_id=c.tenant_id))")
    elif result == "terjawab":
        having = " AND c.turns > 0"
    elif result == "tidak_terjawab":
        having = " AND c.turns <= 0"
    base = (
        "FROM calls c WHERE c.tenant_id = ?"
        + having
    )
    with _dbc._conn() as c:
        total = c.execute(f"SELECT COUNT(*) {base}", (tenant_id,)).fetchone()[0]
        rows = c.execute(
            f"SELECT c.call_id, c.started_at, c.ended_at, c.caller, c.turns, c.e2e_median_ms, c.entry_context, "
            f"(EXISTS(SELECT 1 FROM reservations r WHERE r.call_id=c.call_id AND r.tenant_id=c.tenant_id) "
            f"OR EXISTS(SELECT 1 FROM tickets t WHERE t.call_id=c.call_id AND t.tenant_id=c.tenant_id)) AS has_reservation "
            f"{base} ORDER BY c.started_at DESC LIMIT ? OFFSET ?",
            (tenant_id, limit, offset),
        ).fetchall()
    items = [dict(r) for r in rows]
    for it in items:
        if it.pop("has_reservation"):
            it["result"] = "reservasi"
        elif (it.get("turns") or 0) > 0:
            it["result"] = "terjawab"
        else:
            it["result"] = "tidak_terjawab"
    return {"items": items, "total": int(total)}


def analytics_summary(tenant_id: str, days: int = 7) -> dict:
    """Agregasi analitik per tenant utk N hari terakhir (INT-07).

    - dialihkan = ticket dgn status 'escalated' dlm rentang (proxy: event
      intervensi tidak dipersist — lihat runs/INT-06/result.md).
    - per_hari: bar harian panggilan + terjawab (tanggal lokal dari started_at).
    - ISSUE-02: reservasi_dibuat = baris `reservations` + tiket booking (voice
      menulis tickets) — konsisten dengan /api/reservations yang memproyeksikan
      tiket. Tiket escalated dihitung di kedua sisi (dialihkan + reservasi)
      seperti sebelum fix untuk baris reservations berstatus escalated.
    """
    cutoff = (
        __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        - __import__("datetime").timedelta(days=days)
    ).isoformat()
    with _dbc._conn() as c:
        row = c.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(CASE WHEN turns > 0 THEN 1 ELSE 0 END), 0) AS terjawab, "
            "COALESCE(AVG(CASE WHEN turns > 0 THEN "
            "  (julianday(ended_at) - julianday(started_at)) * 86400 END), 0) AS durasi_avg "
            "FROM calls WHERE tenant_id = ? AND started_at >= ?",
            (tenant_id, cutoff),
        ).fetchone()
        reservasi = c.execute(
            "SELECT COUNT(*) FROM reservations WHERE tenant_id = ? AND created_at >= ?",
            (tenant_id, cutoff),
        ).fetchone()[0]
        tiket_booking = c.execute(
            # ISSUE-02: hanya tiket booking (punya tanggal/jam/kebutuhan), bukan
            # tiket info/eskalasi tanpa detail — selaras proyeksi /api/reservations.
            "SELECT COUNT(*) FROM tickets WHERE tenant_id = ? AND created_at >= ? "
            "AND (json_extract(slots_json, '$.tanggal') IS NOT NULL "
            "OR json_extract(slots_json, '$.jam') IS NOT NULL "
            "OR json_extract(slots_json, '$.kebutuhan') IS NOT NULL)",
            (tenant_id, cutoff),
        ).fetchone()[0]
        reservasi = (reservasi or 0) + (tiket_booking or 0)
        dialihkan = c.execute(
            "SELECT COUNT(*) FROM tickets WHERE tenant_id = ? AND status = 'escalated' "
            "AND created_at >= ?",
            (tenant_id, cutoff),
        ).fetchone()[0]
        per_hari = [
            {"tanggal": r["tanggal"], "panggilan": r["panggilan"], "terjawab": r["terjawab"]}
            for r in c.execute(
                "SELECT substr(started_at, 1, 10) AS tanggal, COUNT(*) AS panggilan, "
                "COALESCE(SUM(CASE WHEN turns > 0 THEN 1 ELSE 0 END), 0) AS terjawab "
                "FROM calls WHERE tenant_id = ? AND started_at >= ? "
                "GROUP BY substr(started_at, 1, 10) ORDER BY tanggal ASC",
                (tenant_id, cutoff),
            ).fetchall()
        ]
    return {
        "days": days,
        "total_panggilan": int(row["total"] or 0),
        "terjawab": int(row["terjawab"] or 0),
        "durasi_rata_rata_s": round(float(row["durasi_avg"] or 0), 1),
        "reservasi_dibuat": int(reservasi or 0),
        "dialihkan": int(dialihkan or 0),
        "per_hari": per_hari,
    }


def entry_context_summary(tenant_id: str = "default") -> list[dict]:
    """FUN-02: hitungan panggilan per titik masuk demo (dashboard chips).

    NULL entry_context (jalur non-demo / demo tanpa konteks) = 'lainnya'."""
    from .migrate import init_db

    init_db()
    conn = _dbc._connect()
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT COALESCE(entry_context, 'lainnya') AS entry, COUNT(*) AS n "
            "FROM calls WHERE tenant_id = ? GROUP BY entry ORDER BY n DESC",
            (tenant_id,),
        ).fetchall()
        return [{"entry": r["entry"], "count": int(r["n"])} for r in rows]
    finally:
        conn.close()
