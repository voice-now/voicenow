"""Schedule layer — extracted from src/storage.py (no behavior change).

Preserves resource_schedule schema resource_type/date/slot_label exactly.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import yaml


# B2B-10 DDL — keep verbatim for grep/schema verification
_RESOURCE_SCHEDULE_DDL = """
CREATE TABLE IF NOT EXISTS resource_schedule (
  id              INTEGER PRIMARY KEY,
  resource_type   TEXT NOT NULL,
  date            TEXT NOT NULL,
  slot_label      TEXT,
  capacity        INTEGER,
  blackout        INTEGER DEFAULT 0
);
"""

# Full DDL stored here; src/storage.py SCHEMA reuses via import to keep single truth if needed,
# but DDL string is duplicated in SCHEMA for standalone readability — this constant is the
# canonical DDL for schedule module tests/grep.


def _connect() -> sqlite3.Connection:
    from src.storage import DB_PATH

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def save_schedule(rows: list[dict]) -> int:
    """Bulk insert jadwal resource. Setiap row: {resource_type, date, slot_label?,
    capacity?, blackout?}. Return lastrowid (atau 0 kalau empty)."""
    if not rows:
        return 0
    from src.storage import init_db

    init_db()
    conn = _connect()
    try:
        cur = conn.executemany(
            """INSERT INTO resource_schedule(resource_type, date, slot_label, capacity, blackout)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (
                    r["resource_type"],
                    r["date"],
                    r.get("slot_label"),
                    r.get("capacity"),
                    r.get("blackout", 0),
                )
                for r in rows
            ],
        )
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def find_schedule(
    resource_type: str,
    date: str,
    slot_label: str | None = None,
) -> list[dict]:
    """Cari row schedule by resource_type + ISO date. slot_label optional
    (kalau None → semua slot di tanggal itu)."""
    from src.storage import init_db

    init_db()
    sql = (
        "SELECT id, resource_type, date, slot_label, capacity, blackout "
        "FROM resource_schedule WHERE resource_type = ? AND date = ?"
    )
    args: list = [resource_type, date]
    if slot_label is not None:
        sql += " AND slot_label = ?"
        args.append(slot_label)
    conn = _connect()
    try:
        cur = conn.execute(sql, args)
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def set_blackout(resource_type: str, date: str, on: bool = True) -> None:
    """Set blackout=1 untuk semua row (resource_type, date) — utility."""
    from src.storage import init_db

    init_db()
    conn = _connect()
    try:
        conn.execute(
            "UPDATE resource_schedule SET blackout = ? WHERE resource_type = ? AND date = ?",
            (1 if on else 0, resource_type, date),
        )
        conn.commit()
    finally:
        conn.close()


def _seed_resource_schedule_from_profiles() -> int:
    """Bootstrap resource_schedule dari ``data/profiles/*.yaml``. Idempotent:
    skip kalau tabel sudah ada isinya (production manual seed diprioritaskan).
    B2B-P2-FIX: review menemukan YAML seed decorative-only. Wire ke init_db()
    supaya fresh install punya jadwal tanpa harus seeding manual.

    Returns jumlah row ditambah (untuk assertion/testing).

    ponytail: insert langsung (tidak via save_schedule) untuk menghindari
    rekursi save_schedule → init_db → seeder. Upgrade: extract helper
    insert_schedule_rows() kalau lebih dari satu caller butuh bulk insert.
    """
    conn = _connect()
    try:
        cur = conn.execute("SELECT COUNT(*) FROM resource_schedule")
        if cur.fetchone()[0] > 0:
            return 0
    finally:
        conn.close()
    from src.storage import PROFILES_PATH

    if not PROFILES_PATH.exists():
        return 0
    rows: list[dict] = []
    blackout_dates: list[tuple[str, str]] = []
    today = datetime.now().date()
    for yaml_path in PROFILES_PATH.glob("*.yaml"):
        try:
            profile = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        vertical = profile.get("vertical")
        if not vertical:
            continue
        availability = profile.get("availability") or {}
        slots_cfg = availability.get("slots_per_area_capacity") or {}
        for _area, slot_list in slots_cfg.items():
            for slot in slot_list or []:
                slot_label = slot.get("slot_label")
                capacity = slot.get("capacity")
                if slot_label is None or capacity is None:
                    continue
                for offset in range(7):
                    rows.append(
                        {
                            "resource_type": vertical,
                            "date": (today + timedelta(days=offset)).isoformat(),
                            "slot_label": slot_label,
                            "capacity": capacity,
                            "blackout": 0,
                        }
                    )
        for date_iso in availability.get("blackout_dates") or []:
            if isinstance(date_iso, str):
                blackout_dates.append((vertical, date_iso))
    if rows:
        conn = _connect()
        try:
            conn.executemany(
                """INSERT INTO resource_schedule(resource_type, date, slot_label, capacity, blackout)
                   VALUES (?, ?, ?, ?, ?)""",
                [
                    (
                        r["resource_type"],
                        r["date"],
                        r["slot_label"],
                        r["capacity"],
                        r["blackout"],
                    )
                    for r in rows
                ],
            )
            conn.commit()
        finally:
            conn.close()
    for vtype, date_iso in blackout_dates:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE resource_schedule SET blackout = ? WHERE resource_type = ? AND date = ?",
                (1, vtype, date_iso),
            )
            conn.commit()
        finally:
            conn.close()
    return len(rows) + len(blackout_dates)
