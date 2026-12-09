from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import src.retention as _pkg  # late-bound: callers patch this name on the package

from .constants import ACTIVE_TICKET, TENANT_TABLES, _INBOX_TABLES, _INBOX_TARGET
from .errors import RetentionError


def _ro(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)


def _ts_recent(ts: str | None, now: float, guard_s: int, naive_utc: bool = False) -> bool:
    """Guard aktif. Naive = waktu lokal (storage: datetime.now()), kecuali kolom
    CURRENT_TIMESTAMP SQLite (tickets) yang UTC. Tak valid/kosong → dianggap
    baru (skip), bukan dihapus."""
    if not ts:
        return True
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return True
    if dt.tzinfo is None and naive_utc:
        dt = dt.replace(tzinfo=timezone.utc)
    ts_epoch = dt.timestamp() if dt.tzinfo else time.mktime(dt.timetuple())
    return now - ts_epoch < guard_s


def _row_rule(table: str, category: str) -> str:
    if category == "demo-transcript":
        return "event_type IN ('user_turn','agent_turn')"
    if table == "ticket_wa_intent_events":
        return "intent_id IN (SELECT id FROM ticket_wa_intents WHERE tenant_id = ?)"
    return "tenant_id = ?"


def _rows(conn: sqlite3.Connection, table: str, category: str, tenant: str, ids: list[int] | None = None):
    if table == "call_followup_events":
        sql = ("SELECT e.rowid, e.created_at, COALESCE(t.status, 'orphan'), "
               "e.call_id || char(0) || e.event_id, NULL, e.created_at "
               "FROM call_followup_events e LEFT JOIN tickets t ON t.id=e.ticket_id "
               "AND t.tenant_id=e.tenant_id AND t.call_id=e.call_id WHERE e.tenant_id=? AND t.id IS NULL")
        params: list = [tenant]
        if ids is not None:
            sql += f" AND e.rowid IN ({','.join('?' * len(ids))})"
            params += ids
        return conn.execute(sql + " ORDER BY e.rowid", params).fetchall()
    cols = {
        "demo_events": "id, ts, event_type, NULL, NULL, ts",
        "tickets": "id, updated_at, status, NULL, NULL, created_at",
        "calls": "rowid, started_at, ended_at, call_id, NULL, started_at",
        "reservations": "id, created_at, status, NULL, NULL, created_at",
        "chat_events": "id, ts, status, NULL, NULL, ts",
        "ticket_wa_intents": "id, updated_at, status, NULL, NULL, created_at",
        "ticket_wa_intent_events": "id, ts, kind, NULL, NULL, ts",
        "message_templates": "id, updated_at, 'active', NULL, NULL, created_at",
    }[table]
    idcol = "rowid" if table == "calls" else "id"
    sql = f"SELECT {cols} FROM {table} WHERE {_row_rule(table, category)}"  # noqa: S608 — nama tabel dari konstanta
    params: list = [] if category == "demo-transcript" else [tenant]
    if ids is not None:
        sql += f" AND {idcol} IN ({','.join('?' * len(ids))})"
        params += ids
    return conn.execute(sql + f" ORDER BY {idcol}", params).fetchall()


def _ts_valid(ts: str | None, *, naive_utc: bool = False) -> bool:
    """True bila timestamp parseable (bukan bukti umur — hanya validitas)."""
    if not ts or not isinstance(ts, str):
        return False
    try:
        datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _row_reason(table: str, row, now: float, guard_s: int, *, authoritative: bool = False) -> str | None:
    _id, ts, state, _cid, _ = row[:5]
    if table == "calls" and state is None:
        # Panggilan sedang berjalan (active unrequested): tak pernah dihapus,
        # bahkan di bawah otoritas kanonis — permintaan terverifikasi tak bisa
        # mencakup panggilan yang dimulai setelah verifikasi.
        return "active_call"
    if authoritative:
        # Di bawah otoritas hapus terverifikasi milik sendiri, filter
        # housekeeping aktif/recent lokal digantikan otoritas kanonis: open/
        # recent VALID ikut eligible. Timestamp INVALID tetap HOLD (bukan
        # eligible, bukan hapus permanen). Foreign/billing/consent tak pernah
        # masuk scope TENANT_TABLES/tenant ini.
        if not _ts_valid(ts, naive_utc=table in ("tickets", "call_followup_events")):
            return "invalid_ts_hold"
        return None
    if table == "message_templates":
        # Saved tenant configuration is retained until an authorized account
        # deletion; ordinary record housekeeping must not erase reusable text.
        return "tenant_configuration"
    if table in ("tickets", "call_followup_events") and state in ACTIVE_TICKET:
        return "active_ticket"
    if _ts_recent(ts, now, guard_s, naive_utc=table in ("tickets", "call_followup_events")):
        return "active_or_recent_or_invalid_ts"
    return None


def _row_identity(table: str, row) -> dict:
    # calls.rowid berubah saat rekonstruksi/VACUUM; call_id + waktu mulai tetap.
    # Tabel lain memakai PK AUTOINCREMENT + waktu pembuatan (bukan updated_at).
    if table == "call_followup_events":
        call_id, event_id = row[3].split("\0", 1)
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", event_id):
            event_id = "sha256:" + hashlib.sha256(event_id.encode()).hexdigest()
        return {"key": hashlib.sha256((call_id + "\0" + event_id).encode()).hexdigest(), "born": str(row[5])}
    return {"key": row[3] if table == "calls" else row[0], "born": str(row[5])}


def _tables(category: str) -> tuple[str, ...]:
    return ("demo_events",) if category == "demo-transcript" else TENANT_TABLES


def _ticket_followups_snapshot(conn: sqlite3.Connection, tenant: str, ticket_id: int) -> tuple[str, int]:
    """Content-free fingerprint of both tenant-scoped follow-up tables.

    The caller must hold a consistent read transaction during preview or an
    IMMEDIATE write transaction during apply. Missing tables are represented
    explicitly, so a schema change also requires a fresh preview.
    """
    tables = ("ticket_manual_call_followups", "call_followup_events")
    existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    snapshot = []
    total = 0
    for table in tables:
        if table not in existing:
            snapshot.append([table, None])
            continue
        rows = conn.execute(f"SELECT * FROM {table} WHERE tenant_id=? AND ticket_id=?",  # noqa: S608
                            (tenant, ticket_id)).fetchall()
        def safe_value(value):
            return {"blob_hex": value.hex()} if isinstance(value, bytes) else value
        encoded = sorted(json.dumps([safe_value(value) for value in row], ensure_ascii=True,
                                    separators=(",", ":")) for row in rows)
        total += len(encoded)
        snapshot.append([table, encoded])
    digest = hashlib.sha256(json.dumps(snapshot, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
    return digest, total


def _preview_rows(db: Path, category: str, tenant: str, now: float, guard_s: int, max_items: int):
    targets, skipped = [], []
    with _ro(db) as conn:
        conn.execute("BEGIN")
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in _tables(category):
            if table not in existing:
                continue
            for row in _pkg._rows(conn, table, category, tenant):
                rid = f"{table}:{row[0]}"
                reason = _row_reason(table, row, now, guard_s)
                if reason:
                    skipped.append({"id": rid, "reason": reason})
                elif len(targets) < max_items:
                    target = {"id": rid, "fp": [str(row[1]), str(row[2])],
                              "identity": _row_identity(table, row)}
                    if table == "tickets":
                        target["followups_fp"] = _ticket_followups_snapshot(conn, tenant, row[0])[0]
                    targets.append(target)
                else:
                    skipped.append({"id": rid, "reason": "batch_limit"})
    return targets, skipped


def _preview_rows_canonical(db: Path, tenant: str, now: float, guard_s: int, max_items: int):
    """Preview baris authoritative: tenant milik sendiri, tiket open/recent
    ikut eligible (otoritas kanonis menggantikan filter housekeeping lokal).
    Foreign-tenant, billing/consent, snapshot/replay tidak disentuh (di luar
    TENANT_TABLES/tenant ini)."""
    targets, skipped = [], []
    with _ro(db) as conn:
        conn.execute("BEGIN")
        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        present = existing & _INBOX_TABLES
        if present and present != _INBOX_TABLES:
            raise RetentionError("skema inbox tidak lengkap — HOLD")
        if present:
            if max_items > 0:
                targets.append(dict(_INBOX_TARGET))
            else:
                skipped.append({"id": "inbox:tenant", "reason": "batch_limit"})
        for table in _tables("tenant-records"):
            if table not in existing:
                continue
            for row in _pkg._rows(conn, table, "tenant-records", tenant):
                rid = f"{table}:{row[0]}"
                reason = _row_reason(table, row, now, guard_s, authoritative=True)
                if reason:
                    skipped.append({"id": rid, "reason": reason})
                elif len(targets) < max_items:
                    target = {"id": rid, "fp": [str(row[1]), str(row[2])],
                              "identity": _row_identity(table, row)}
                    if table == "tickets":
                        target["followups_fp"] = _ticket_followups_snapshot(conn, tenant, row[0])[0]
                    targets.append(target)
                else:
                    skipped.append({"id": rid, "reason": "batch_limit"})
    return targets, skipped


def _apply_rows(db: Path, category: str, tenant: str, todo: list[dict], guard_s: int,
                deadline: float, res: dict, now: float | None, *,
                authoritative: bool = False) -> None:
    by_table: dict[str, dict[int, dict]] = {}
    for t in todo:
        table, rid = t["id"].split(":", 1)
        by_table.setdefault(table, {})[int(rid)] = t
    for table in _tables(category):
        planned = by_table.get(table)
        if not planned:
            continue
        if time.monotonic() > deadline:
            res["remaining"] += len(planned)
            continue
        conn = sqlite3.connect(str(db), timeout=5, isolation_level=None)
        try:
            conn.execute("PRAGMA secure_delete=ON")  # best-effort, bukan jaminan fisik
            conn.execute("BEGIN IMMEDIATE")
            cur_now = time.time() if now is None else now
            current = {r[0]: r for r in _pkg._rows(conn, table, category, tenant, list(planned))}
            ok_ids = []
            for rid, target in planned.items():
                row = current.get(rid)
                if row is None:
                    res["already_absent"].append(f"{table}:{rid}")
                elif _row_reason(table, row, cur_now, guard_s, authoritative=authoritative):
                    res["skipped"].append({"id": f"{table}:{rid}", "reason": _row_reason(table, row, cur_now, guard_s, authoritative=authoritative)})
                elif ([str(row[1]), str(row[2])] != target["fp"]
                      or _row_identity(table, row) != target["identity"]):
                    res["skipped"].append({"id": f"{table}:{rid}", "reason": "changed_since_plan"})
                elif table == "tickets" and (
                    (snap := _ticket_followups_snapshot(conn, tenant, rid))[0] != target.get("followups_fp")
                    and (target.get("followups_fp") is not None or snap[1] > 0)
                ):
                    # Legacy plans/journals have no child proof: allow only if
                    # there are no child rows. Never infer coverage from parent.
                    res["skipped"].append({"id": f"{table}:{rid}", "reason": "followups_changed_since_plan"})
                else:
                    ok_ids.append(rid)
            if ok_ids:
                if table == "tickets" and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ticket_manual_call_followups'"
                ).fetchone():
                    conn.execute(
                        "DELETE FROM ticket_manual_call_followups WHERE tenant_id=? AND ticket_id IN "
                        f"({','.join('?' * len(ok_ids))})", [tenant, *ok_ids])
                if table == "tickets" and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='call_followup_events'"
                ).fetchone():
                    # Remove the event linkage in the same transaction as its
                    # parent, including on journal replay into a restored DB.
                    conn.execute(
                        "DELETE FROM call_followup_events WHERE tenant_id=? AND ticket_id IN "
                        f"({','.join('?' * len(ok_ids))})", [tenant, *ok_ids])
                if table == "ticket_wa_intent_events":
                    conn.execute(
                        "UPDATE ticket_wa_intents SET attempt_token=NULL, attempt_at=NULL, "
                        "detail='privacy_deletion' WHERE tenant_id=? AND id IN "
                        f"(SELECT intent_id FROM ticket_wa_intent_events WHERE id IN ({','.join('?' * len(ok_ids))}))",
                        [tenant, *ok_ids])
                idcol = "rowid" if table in ("calls", "call_followup_events") else "id"
                params: list = ([] if category == "demo-transcript" else [tenant]) + ok_ids
                conn.execute(
                    f"DELETE FROM {table} WHERE {_row_rule(table, category)} "  # noqa: S608
                    f"AND {idcol} IN ({','.join('?' * len(ok_ids))})", params,
                )
            conn.execute("COMMIT")
            res["deleted"] += [f"{table}:{rid}" for rid in ok_ids]
        except sqlite3.Error as e:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            res["errors"].append({"id": table, "error": type(e).__name__})
        finally:
            conn.close()

