"""Reservation and booking read/write domain (manual + voice legacy path).

`list_reservations` merges legacy `reservations` rows with a READ-ONLY
projection of booking tickets (ISSUE-02): voice writes tickets, the dashboard
sees reservations. No writes are duplicated into `tickets` here.
Formerly part of src/storage.py (T-11 / B2B-06).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from .connections import _connect, _conn
from .migrate import init_db
from .tickets import insert_ticket

log = logging.getLogger(__name__)


def _shadow_tickets_enabled() -> bool:
    # ISSUE-02: shadow reservations/bookings→tickets DIMATIKAN permanen (arah
    # tulis tunggal voice→tickets + proyeksi read-only). Fungsi dipertahankan
    # agar flag env lama tak error bila masih di-set.
    return False


def save_reservation(call_id: str, **fields) -> int:
    """Simpan satu reservasi. Field `tanggal` disimpan APA ADANYA.

    Field yang dikenal: nama, tanggal, malam, pax, catatan.
    Mengembalikan id baris (auto-increment).

    ISSUE-02: save_reservation TAK LAGI menulis shadow ke `tickets` — arah
    tulis tunggal kini voice→tickets (capture_request) dan /api/reservations
    memproyeksikan tiket secara read-only. Shadow lama (reservations→tickets)
    justru menggandakan baris di /reservations (direct + proyeksi).
    """
    init_db()
    tenant_id = fields.pop("tenant_id", "default")
    nama = fields.get("nama")
    tanggal = fields.get("tanggal")  # APA ADANYA — string dari LLM.
    malam = fields.get("malam")
    pax = fields.get("pax")
    catatan = fields.get("catatan")
    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT INTO reservations(call_id, created_at, nama, tanggal, malam, pax, catatan, tenant_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                call_id,
                datetime.now().isoformat(),
                nama,
                tanggal,
                malam,
                pax,
                catatan,
                tenant_id,
            ),
        )
        conn.commit()
        rid = int(cur.lastrowid or 0)
    finally:
        conn.close()
    return rid


def list_reservations(
    limit: int = 20,
    tanggal: str | None = None,
    nama: str | None = None,
    tenant_id: str | None = None,
    ticket_id: int | None = None,
    call_id: str | None = None,
) -> list[dict]:
    """Kembalikan list dict reservasi terbaru, masing-masing punya field
    nama/tanggal/pax terisi (atau None).

    Optional filters:
      tanggal: substring match (LIKE '%...%') pada kolom tanggal
      nama: substring match (LIKE '%...%') pada kolom nama
      tenant_id: when not None, filter by tenant_id

    ISSUE-02 (11 Okt 2026): voice menulis `tickets` via capture_request, bukan
    `reservations` (save_reservation hanya dipakai dashboard manual / legacy).
    Supaya permintaan panggilan tampil di /reservations, fungsi ini memproyeksikan
    tiket booking (kebutuhan/nama/tanggal/jam/pax/catatan di slots_json) sebagai
    baris reservasi — status ticket `open` = "menunggu konfirmasi staff", BUKAN
    booking final. Proyeksi read-only: tanpa insert ke `reservations`, tanpa
    duplikasi saat redelivery (satu tiket per call_id), tenant selalu difilter.
    """
    # LF-081: ticket_id / call_id = one request opened by deep link (Dashboard, Inbox,
    # command palette), also outside the newest-N list.
    single = ticket_id is not None or call_id is not None
    direct = [] if single else list(_list_reservations_direct(
        limit=limit, tanggal=tanggal, nama=nama, tenant_id=tenant_id))
    projected = list(_project_tickets_as_reservations(
        tanggal=tanggal, nama=nama, tenant_id=tenant_id, ticket_id=ticket_id, call_id=call_id))
    if tanggal:
        projected = [r for r in projected if tanggal.lower() in str(r.get("tanggal") or "").lower()]
    if nama:
        projected = [r for r in projected if nama.lower() in str(r.get("nama") or "").lower()]
    # Direct rows keep numeric ids; projected use ticket:<id> — no id collision.
    # Order: newest first by created_at string (ISO in both tables).
    merged = sorted(direct + projected,
                    key=lambda r: str(r.get("created_at") or ""), reverse=True)
    return merged[: max(0, int(limit))]


# ISSUE-02: pemetaan status tiket → status reservasi (satu arah, read-only).
# `open` = permintaan tercatat, menunggu konfirmasi staff — BUKAN booking final.
_TICKET_TO_RESERVATION_STATUS = {
    "open": "baru",
    "escalated": "baru",
    "confirmed": "confirmed",
    "completed": "done",
    "cancelled": "cancelled",
    "failed": "cancelled",
}


def _project_tickets_as_reservations(
    tanggal: str | None = None,
    nama: str | None = None,
    tenant_id: str | None = None,
    ticket_id: int | None = None,
    call_id: str | None = None,
) -> list[dict]:
    """Proyeksi tiket booking → baris reservasi (read-only, tanpa write).

    Idempotency: capture_request merge per call_id (satu tiket per panggilan),
    jadi redelivery/retry tak menambah baris. Isolasi tenant: tiket hanya
    dibaca bila tenant_id sama persis (tenant None = tanpa filter, pola lama).
    Tiket tanpa tanggal/jam/nama tidak diproyeksikan (tetap di /operations).
    Redelivery tak menambah baris karena capture_request merge per call_id.
    """
    where = "WHERE 1=1"
    args: list = []
    if tenant_id is not None:
        where += " AND tenant_id = ?"
        args.append(tenant_id)
    if ticket_id is not None:
        where += " AND id = ?"
        args.append(int(ticket_id))
    if call_id is not None:
        where += " AND call_id = ?"
        args.append(str(call_id))
    # ISSUE-02: the list shows booking tickets only (tanggal/jam/kebutuhan). A ticket
    # opened by id/call (Dashboard queue, Inbox) is shown whatever it holds — the
    # queue counts every open ticket and /reservations is the only console (LF-034).
    if ticket_id is None and call_id is None:
        where += (" AND (json_extract(slots_json, '$.tanggal') IS NOT NULL"
                  " OR json_extract(slots_json, '$.jam') IS NOT NULL"
                  " OR json_extract(slots_json, '$.kebutuhan') IS NOT NULL)")
    init_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, call_id, created_at, slots_json, status, tenant_id "
            f"FROM tickets {where} ORDER BY id DESC LIMIT 500",
            args,
        ).fetchall()
        # Asal permintaan dibuktikan baris `calls` tenant yang sama (ditulis
        # pipeline panggilan/relay, tidak bisa dibuat lewat API tiket) — bukan
        # sekadar call_id yang tercatat di tiket.
        call_ids = sorted({r["call_id"] for r in rows if r["call_id"]})
        known_calls: dict = {}
        for i in range(0, len(call_ids), 400):
            chunk = call_ids[i:i + 400]
            q = ("SELECT call_id, started_at, tenant_id FROM calls WHERE call_id IN (%s)"
                 % ",".join("?" * len(chunk)))
            for c in conn.execute(q, chunk).fetchall():
                known_calls[c["call_id"]] = dict(c)
    finally:
        conn.close()
    from src.ticket_wa import agent_tz, customer_name, normalize_time, resolve_request_date

    tz_label = agent_tz()[1]
    out: list[dict] = []
    for r in rows:
        try:
            slots = json.loads(r["slots_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            slots = {}
        if not isinstance(slots, dict):
            slots = {}
        nama_v = slots.get("nama") or slots.get("penelepon")
        tanggal_v = slots.get("tanggal")
        jam_v = slots.get("jam")
        # Tanggal/jam disimpan APA ADANYA dari ucapan ("Kamis, 15 Oktober 2026",
        # "Kamis depan", "18.00") — bukan DATE; "None" tak pernah dirender.
        if tanggal_v and jam_v:
            waktu = f"{tanggal_v} {jam_v}"
        else:
            waktu = tanggal_v or jam_v
        try:
            pax_v = slots.get("pax")
            pax_v = int(pax_v) if pax_v is not None and str(pax_v).strip() != "" else None
        except (TypeError, ValueError):
            pax_v = None
        when = resolve_request_date(tanggal_v, r["created_at"])
        call = known_calls.get(r["call_id"]) if r["call_id"] else None
        label = str(slots.get("penelepon") or "").strip()
        out.append({
            "id": f"ticket:{r['id']}",
            "ticket_id": int(r["id"]),
            "call_id": r["call_id"],
            "created_at": r["created_at"],
            "nama": nama_v,
            # Nama yang disebut pelanggan vs label layar panggilan WhatsApp
            # (relay NR-17 menyalin label ke `nama` bila kosong; '~' = nama profil).
            "customer_name": customer_name(slots) or None,
            "caller_label": label.lstrip("~").strip() or None,
            "tanggal": waktu,
            "date": when["date"],
            "date_said": when["said"],
            "date_basis": when["basis"],
            "time": normalize_time(jam_v),
            "time_said": str(jam_v).strip() if jam_v else None,
            "tz": tz_label,
            "malam": slots.get("malam"),
            "pax": pax_v,
            "catatan": str(slots["catatan"]).strip() if slots.get("catatan") else None,
            "kebutuhan": str(slots["kebutuhan"]).strip() if slots.get("kebutuhan") else None,
            "status": _TICKET_TO_RESERVATION_STATUS.get(
                str(r["status"] or ""), "baru"),
            "ticket_status": r["status"],
            "tenant_id": r["tenant_id"],
            "source": "ticket",
            # LF-125: chat tickets (call_id chat-…) are not unsynced calls.
            "origin": ("call" if call and call["tenant_id"] == r["tenant_id"]
                       else "chat" if str(r["call_id"] or "").startswith("chat-")
                       else "call_unlinked" if r["call_id"] else "manual"),
            "call_started_at": call["started_at"] if call and call["tenant_id"] == r["tenant_id"] else None,
        })
    return out


def _list_reservations_direct(
    limit: int = 20,
    tanggal: str | None = None,
    nama: str | None = None,
    tenant_id: str | None = None,
) -> list[dict]:
    sql = (
        "SELECT id, call_id, created_at, nama, tanggal, malam, pax, catatan, status, tenant_id "
        "FROM reservations"
    )
    clauses: list[str] = []
    args: list = []
    if tenant_id is not None:
        clauses.append("tenant_id = ?")
        args.append(tenant_id)
    if tanggal:
        clauses.append("tanggal LIKE ?")
        args.append(f"%{tanggal}%")
    if nama:
        clauses.append("nama LIKE ?")
        args.append(f"%{nama}%")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(sql, args)
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def update_reservation(id: int, **fields) -> dict:
    """Update reservasi by id. Allowed fields: nama, tanggal, malam, pax, catatan.
    Return updated row as dict. Raise ValueError jika id tidak ada atau field invalid.
    """
    allowed = {"nama", "tanggal", "malam", "pax", "catatan"}
    invalid = set(fields.keys()) - allowed
    if invalid:
        raise ValueError(f"invalid fields: {invalid}")
    if not fields:
        raise ValueError("fields kosong")
    set_clause = ", ".join(f"{k} = ?" for k in fields.keys())
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(
            f"UPDATE reservations SET {set_clause} WHERE id = ?",
            (*fields.values(), id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"id {id} tidak ditemukan")
        conn.commit()
        row = conn.execute(
            "SELECT id, call_id, created_at, nama, tanggal, malam, pax, catatan, status "
            "FROM reservations WHERE id = ?",
            (id,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


# ---------- B2B-06: bookings (engine generik, semua vertikal) -------------------


def save_booking(call_id: str, resource_type: str, slots: dict) -> int:
    """Simpan satu booking generik. `slots` dinamis per vertikal → slots_json."""
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT INTO bookings(call_id, created_at, resource_type, slots_json)
               VALUES (?, ?, ?, ?)""",
            (
                call_id,
                datetime.now().isoformat(),
                resource_type,
                json.dumps(slots or {}, ensure_ascii=False),
            ),
        )
        conn.commit()
        bid = int(cur.lastrowid or 0)
    finally:
        conn.close()
    if _shadow_tickets_enabled():
        try:
            insert_ticket(vertical=resource_type, call_id=call_id, slots_json=json.dumps(slots or {}, ensure_ascii=False))
        except Exception as e:
            log.warning("shadow insert_ticket from save_booking failed: %s", e)
    return bid


def find_bookings(
    nama: str | None = None,
    tanggal: str | None = None,
    resource_type: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """Cari booking by nama/tanggal via json_extract pada slots_json + resource_type."""
    sql = "SELECT id, call_id, created_at, resource_type, slots_json, status FROM bookings"
    clauses: list[str] = []
    args: list = []
    if nama:
        clauses.append("json_extract(slots_json, '$.nama') = ?")
        args.append(nama)
    if tanggal:
        clauses.append("json_extract(slots_json, '$.tanggal') = ?")
        args.append(tanggal)
    if resource_type:
        clauses.append("resource_type = ?")
        args.append(resource_type)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    init_db()
    conn = _connect()
    try:
        cur = conn.execute(sql, args)
        rows = []
        for row in cur.fetchall():
            d = dict(row)
            try:
                d["slots"] = json.loads(d.pop("slots_json") or "{}")
            except json.JSONDecodeError:
                d["slots"] = {}
            rows.append(d)
        return rows
    finally:
        conn.close()


def update_booking(id: int, fields: dict) -> dict:
    """Merge `fields` ke slots_json booking by id. Return row terbaru.

    Raise ValueError jika id tidak ada atau fields kosong.
    """
    if not fields:
        raise ValueError("fields kosong")
    init_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT slots_json FROM bookings WHERE id = ?", (id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"id {id} tidak ditemukan")
        try:
            slots = json.loads(row["slots_json"] or "{}")
        except json.JSONDecodeError:
            slots = {}
        slots.update(fields)
        conn.execute(
            "UPDATE bookings SET slots_json = ? WHERE id = ?",
            (json.dumps(slots, ensure_ascii=False), id),
        )
        conn.commit()
        cur = conn.execute(
            "SELECT id, call_id, created_at, resource_type, slots_json, status "
            "FROM bookings WHERE id = ?",
            (id,),
        ).fetchone()
        d = dict(cur)
        d["slots"] = json.loads(d.pop("slots_json") or "{}")
        return d
    finally:
        conn.close()


def has_reservation(call_id: str, tenant_id: str | None = None) -> bool:
    """True bila ada reservasi yang berasal dari call ini (INT-06).

    ISSUE-02: voice menulis `tickets`, jadi tiket booking untuk call ini juga
    dihitung — konsisten dengan list_reservations() yang memproyeksikan tiket.
    """
    with _conn() as c:
        if tenant_id is None:
            owner = c.execute('SELECT tenant_id FROM calls WHERE call_id=?', (call_id,)).fetchone()
            if owner is None or not owner['tenant_id']:
                return False
            tenant_id = owner['tenant_id']
        row = c.execute(
            "SELECT 1 FROM reservations WHERE call_id=? AND tenant_id=? LIMIT 1", (call_id, tenant_id)
        ).fetchone()
        if row is not None:
            return True
        row = c.execute(
            "SELECT 1 FROM tickets WHERE call_id=? AND tenant_id=? LIMIT 1", (call_id, tenant_id)
        ).fetchone()
    return row is not None
