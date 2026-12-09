"""Ticket domain: create/update/find/delete tickets and request tombstones.

All check-then-write paths run under `_ticket_write_txn` (BEGIN IMMEDIATE) so
tenant+call serialisation and deletion hashes stay identical to the original
single-module implementation. Formerly part of src/storage.py (PR-1).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re

from .connections import _conn, _ticket_write_txn


def insert_ticket(vertical: str, call_id: str | None, slots_json: str,
                  status: str = "open", notes: str | None = None, tenant_id: str = "default",
                  escalation_reason: str | None = None, ai_summary: str | None = None) -> int:
    cols = ["vertical", "call_id", "slots_json", "status", "notes", "tenant_id"]
    vals: list = [vertical, call_id, slots_json, status, notes, tenant_id]
    try:
        with _conn() as c:
            have = {row[1] for row in c.execute("PRAGMA table_info(tickets)").fetchall()}
            if "escalation_reason" in have:
                cols += ["escalation_reason", "ai_summary"]
                vals += [escalation_reason, ai_summary]
            cur = c.execute(
                f"INSERT INTO tickets ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                vals,
            )
            c.commit()
            return cur.lastrowid
    except Exception:
        with _conn() as c:
            cur = c.execute(
                "INSERT INTO tickets (vertical, call_id, slots_json, status, notes, tenant_id) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (vertical, call_id, slots_json, status, notes, tenant_id),
            )
            c.commit()
            return cur.lastrowid


def upsert_call_ticket(tenant_id: str, call_id: str, vertical: str, slots_json: str,
                       status: str, notes: str | None, escalation_reason: str | None = None,
                       ai_summary: str | None = None) -> int:
    """NR-17: satu tiket per (tenant, panggilan) — relay dari container tenant.

    Z01-REVIEW03: satu transaksi tulis (relay pertama bersamaan = satu baris) dan
    baris yang sudah final staf (bukan open/escalated) tidak ditimpa relay
    container yang terlambat — id lama dikembalikan, data staf tetap."""
    ticket_id, _, _ = upsert_call_ticket_with_snapshot(
        tenant_id, call_id, vertical, slots_json, status, notes, escalation_reason, ai_summary)
    return ticket_id


def _same_json(left: str, right: str) -> bool:
    try:
        return (json.dumps(json.loads(left), sort_keys=True, ensure_ascii=False, separators=(',', ':'))
                == json.dumps(json.loads(right), sort_keys=True, ensure_ascii=False, separators=(',', ':')))
    except (ValueError, TypeError):
        return left == right


def upsert_call_ticket_with_snapshot(tenant_id: str, call_id: str, vertical: str, slots_json: str,
                                     status: str, notes: str | None, escalation_reason: str | None = None,
                                     ai_summary: str | None = None) -> tuple[int, bool, dict]:
    """Return (id, semantic change, stored snapshot) from one write transaction.

    Late relay updates cannot overwrite staff-finalized tickets or reverse an
    escalation. Duplicates preserve updated_at and do not emit change events.
    """
    columns = ("id, vertical, call_id, created_at, updated_at, slots_json, status, notes, "
               "tenant_id, escalation_reason, ai_summary")
    with _ticket_write_txn() as c:
        _require_live_ticket_source(c, tenant_id, call_id, 'primary')
        rows = c.execute(
            f"SELECT {columns} FROM tickets WHERE tenant_id=? AND call_id=? ORDER BY id DESC LIMIT 2",
            (tenant_id, call_id),
        ).fetchall()
        if len(rows) > 1:
            raise ValueError("ambiguous call ticket")
        row = rows[0] if rows else None
        if row:
            # A late pre-escalation snapshot must not discard the handoff's
            # detail or reverse its status. No ordering proof exists here.
            if row['status'] == 'escalated' and status == 'open':
                return int(row['id']), False, dict(row)
            if str(row["status"] or "open") in ("open", "escalated"):
                next_status = 'escalated' if row['status'] == 'escalated' else status
                next_reason = row['escalation_reason'] if escalation_reason is None else escalation_reason
                next_summary = row['ai_summary'] if ai_summary is None else ai_summary
                same_slots = _same_json(row['slots_json'], slots_json)
                changed = (row['vertical'] != vertical or not same_slots
                           or (row['status'] or 'open') != next_status or row['notes'] != notes
                           or row['escalation_reason'] != next_reason or row['ai_summary'] != next_summary)
                if changed:
                    c.execute(
                        "UPDATE tickets SET vertical=?, slots_json=?, status=?, notes=?, "
                        "escalation_reason=?, ai_summary=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND tenant_id=?",
                        (vertical, row['slots_json'] if same_slots else slots_json, next_status, notes,
                         next_reason, next_summary, row['id'], tenant_id),
                    )
                    current = c.execute(f"SELECT {columns} FROM tickets WHERE id=? AND tenant_id=?",
                                        (row['id'], tenant_id)).fetchone()
                    return int(row['id']), True, dict(current)
            return int(row["id"]), False, dict(row)
        cur = c.execute(
            "INSERT INTO tickets (vertical, call_id, slots_json, status, notes, tenant_id, escalation_reason, ai_summary) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (vertical, call_id, slots_json, status, notes, tenant_id, escalation_reason, ai_summary),
        )
        current = c.execute(f"SELECT {columns} FROM tickets WHERE id=? AND tenant_id=?",
                            (cur.lastrowid, tenant_id)).fetchone()
        return int(cur.lastrowid), True, dict(current)


def escalate_call_ticket(ticket_id: int, tenant_id: str, call_id: str, reason: str,
                         summary: str | None) -> bool:
    """Z01-REVIEW03: eskalasi atomik hanya atas tiket (tenant, call) yang belum
    final staf; rowcount 0 (final/terhapus) bukan sukses."""
    with _conn() as c:
        have = {r[1] for r in c.execute("PRAGMA table_info(tickets)").fetchall()}
        sets, params = "status='escalated', updated_at=CURRENT_TIMESTAMP", []
        if "escalation_reason" in have:
            sets += ", escalation_reason=?, ai_summary=COALESCE(?, ai_summary)"
            params += [reason, summary]
        cur = c.execute(
            f"UPDATE tickets SET {sets} WHERE id=? AND tenant_id=? AND call_id=? "
            "AND COALESCE(status, 'open') IN ('open', 'escalated')",
            params + [ticket_id, tenant_id, call_id],
        )
        c.commit()
    return cur.rowcount == 1


def insert_call_ticket_if_absent(tenant_id: str, call_id: str, vertical: str, slots_json: str,
                                 status: str = "open", notes: str | None = None,
                                 escalation_reason: str | None = None,
                                 ai_summary: str | None = None) -> tuple[int, bool]:
    """Z01-REVIEW03: tiket PERTAMA (tenant, call) dibuat atomik — dua capture
    pertama bersamaan tidak menghasilkan dua baris (tanpa unique index/migrasi).
    (id, True) = dibuat; (id baris yang sudah ada, False) = pemanggil merge."""
    with _ticket_write_txn() as c:
        _require_live_ticket_source(c, tenant_id, call_id, 'primary')
        rows = c.execute(
            "SELECT id FROM tickets WHERE tenant_id=? AND call_id=? ORDER BY id DESC LIMIT 2",
            (tenant_id, call_id),
        ).fetchall()
        if len(rows) > 1:
            raise ValueError("ambiguous call ticket")
        row = rows[0] if rows else None
        if row:
            return int(row["id"]), False
        cols = ["vertical", "call_id", "slots_json", "status", "notes", "tenant_id"]
        vals: list = [vertical, call_id, slots_json, status, notes, tenant_id]
        if escalation_reason is not None or ai_summary is not None:
            have = {r[1] for r in c.execute("PRAGMA table_info(tickets)").fetchall()}
            if "escalation_reason" in have:
                cols += ["escalation_reason", "ai_summary"]
                vals += [escalation_reason, ai_summary]
        cur = c.execute(
            f"INSERT INTO tickets ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals,
        )
        from src.telemetry import queue_ticket_in_transaction
        queue_ticket_in_transaction(c, tenant_id, {'call_id': call_id, 'vertical': vertical,
            'slots': json.loads(slots_json), 'status': status, 'notes': notes,
            'escalation_reason': escalation_reason, 'ai_summary': ai_summary})
        return int(cur.lastrowid), True


def create_followup_ticket(tenant_id: str, call_id: str, event_id: str,
                           vertical: str, slots_json: str) -> int:
    """Persist an identified new request after staff finalized the prior ticket.

    The caller must supply a stable event identity and evidence of a new request.
    This primitive does not classify speech or deliver the ticket to a host.
    """
    ticket_id, _, _ = create_followup_ticket_with_snapshot(tenant_id, call_id, event_id, vertical, slots_json)
    return ticket_id


def create_followup_ticket_with_snapshot(tenant_id: str, call_id: str, event_id: str,
                                         vertical: str, slots_json: str) -> tuple[int, bool, dict]:
    """Store an identified follow-up and return its committed snapshot atomically."""
    if not all(isinstance(v, str) and v.strip() for v in
               (tenant_id, call_id, event_id, vertical, slots_json)):
        raise ValueError("missing followup identity or content")
    if len(event_id) > 160:
        raise ValueError("event identity too long")
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate followup field")
            obj[key] = value
        return obj

    # Retry encoding (whitespace/key order) is not a new source event. Validate
    # at the storage boundary too: workers need not enter through HTTP.
    if len(slots_json) > 25000:
        raise ValueError("followup payload too long")
    slots = json.loads(slots_json, object_pairs_hook=unique_object)
    if (not isinstance(slots, dict) or len(slots) > 20
            or not isinstance(slots.get('kebutuhan'), str) or not slots['kebutuhan'].strip()
            or any(len(k) > 40 or len(str(v)) > 1000 for k, v in slots.items())):
        raise ValueError("invalid followup content")
    canonical = json.dumps(slots, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    digest = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    legacy_digest = "sha256:" + hashlib.sha256(slots_json.encode("utf-8")).hexdigest()
    event_key = "sha256:" + hashlib.sha256(event_id.encode("utf-8")).hexdigest()
    with _ticket_write_txn() as c:
        _require_live_ticket_source(c, tenant_id, call_id, 'event:' + event_key)
        matches = c.execute(
            "SELECT event_id, ticket_id, vertical, slots_json FROM call_followup_events "
            "WHERE tenant_id=? AND call_id=? AND event_id IN (?, ?)",
            (tenant_id, call_id, event_key, event_id),
        ).fetchall()
        if len(matches) > 1:
            raise ValueError("ambiguous followup event")
        prior = matches[0] if matches else None
        if prior:
            # Older local development databases may still contain the raw
            # payload; accept it once and remove that duplicate copy.
            if prior['vertical'] != vertical or not (
                    prior['slots_json'] in (digest, legacy_digest)
                    or _same_json(prior['slots_json'], canonical)):
                raise ValueError("followup event identity conflict")
            stored = c.execute("SELECT * FROM tickets WHERE id=? AND tenant_id=? AND call_id=?",
                               (prior['ticket_id'], tenant_id, call_id)).fetchone()
            if not stored:
                raise ValueError("followup ticket missing")
            if prior['slots_json'] != digest:
                c.execute("UPDATE call_followup_events SET slots_json=? WHERE tenant_id=? AND call_id=? AND event_id=?",
                          (digest, tenant_id, call_id, prior['event_id']))
            return int(prior['ticket_id']), False, dict(stored)
        finalized = c.execute("SELECT 1 FROM tickets WHERE tenant_id=? AND call_id=? "
                              "AND COALESCE(status, 'open') NOT IN ('open', 'escalated') LIMIT 1",
                              (tenant_id, call_id)).fetchone()
        deleted_prior = c.execute('SELECT 1 FROM ticket_request_tombstones WHERE tenant_id=? AND call_hash=?',
            (tenant_id, ticket_request_hashes(tenant_id, call_id, 'primary')[0])).fetchone()
        if not finalized and not deleted_prior:
            raise ValueError("previous ticket not final")
        cur = c.execute("INSERT INTO tickets (tenant_id, call_id, vertical, slots_json, status) "
                        "VALUES (?, ?, ?, ?, 'open')", (tenant_id, call_id, vertical, slots_json))
        from src.telemetry import queue_ticket_in_transaction
        queue_ticket_in_transaction(c, tenant_id, {'call_id': call_id, 'vertical': vertical,
            'status': 'open', 'slots': slots, 'followup_event_id': event_id})
        ticket_id = int(cur.lastrowid)
        c.execute("INSERT INTO call_followup_events "
                  "(tenant_id, call_id, event_id, vertical, slots_json, ticket_id, created_at) "
                  "VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)",
                  (tenant_id, call_id, event_key, vertical, digest, ticket_id))
        stored = c.execute("SELECT * FROM tickets WHERE id=? AND tenant_id=?", (ticket_id, tenant_id)).fetchone()
        return ticket_id, True, dict(stored)


def get_ticket_by_id(ticket_id: int) -> dict | None:
    with _conn() as c:
        try:
            row = c.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, "
                "slots_json, status, notes, tenant_id, escalation_reason, ai_summary "
                "FROM tickets WHERE id = ?",
                (ticket_id,),
            ).fetchone()
        except Exception:
            row = c.execute(
                "SELECT id, vertical, call_id, created_at, updated_at, "
                "slots_json, status, notes, tenant_id FROM tickets WHERE id = ?",
                (ticket_id,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["escalation_reason"] = None
            d["ai_summary"] = None
            return d
    if not row:
        return None
    return dict(row)


def find_tickets(vertical: str | None = None, filters: dict | None = None,
                 limit: int = 5, tenant_id: str | None = None) -> list[dict]:
    try:
        with _conn() as _c:
            _have = {row[1] for row in _c.execute("PRAGMA table_info(tickets)").fetchall()}
    except Exception:
        _have = set()
    _extra = ", escalation_reason, ai_summary" if {"escalation_reason", "ai_summary"} <= _have else ""
    sql = ("SELECT id, vertical, call_id, created_at, updated_at, " +
           f"slots_json, status, notes, tenant_id{_extra} FROM tickets WHERE 1=1")
    params: list = []
    if tenant_id is not None:
        sql += " AND tenant_id = ?"
        params.append(tenant_id)
    if vertical:
        sql += " AND vertical = ?"
        params.append(vertical)
    if filters:
        for key, value in filters.items():
            if value is None or value == "":
                continue
            sql += " AND CAST(json_extract(slots_json, ?) AS TEXT) = CAST(? AS TEXT)"
            params.append(f"$.{key}")
            params.append(str(value))
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _conn() as c:
        rows = c.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def update_ticket(ticket_id: int, slots_json: str | None = None,
                  status: str | None = None, notes: str | None = None,
                  escalation_reason: str | None = None, ai_summary: str | None = None,
                  _set_handoff_null: bool = False, tenant_id: str | None = None) -> bool:
    sets: list[str] = []
    params: list = []
    if slots_json is not None:
        sets.append("slots_json = ?")
        params.append(slots_json)
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if notes is not None:
        sets.append("notes = ?")
        params.append(notes)
    if escalation_reason is not None or _set_handoff_null:
        sets.append("escalation_reason = ?")
        params.append(escalation_reason)
    if ai_summary is not None or _set_handoff_null:
        sets.append("ai_summary = ?")
        params.append(ai_summary)
    if not sets:
        return False
    sets.append("updated_at = CURRENT_TIMESTAMP")
    values = list(params)
    params.append(ticket_id)
    where = "id = ?"
    if tenant_id is not None:
        where += " AND tenant_id = ?"
        params.append(tenant_id)
    sql = f"UPDATE tickets SET {', '.join(sets)} WHERE {where}"
    with _conn() as c:
        try:
            cur = c.execute(sql, params)
        except Exception:
            # DB lama tanpa kolom handoff (kontrak backward-compat NFX-12):
            # ulangi tanpa kolom baru bila pemanggil memintanya.
            if "escalation_reason" not in sql and "ai_summary" not in sql:
                raise
            sets2 = [s for s in sets if not s.startswith(("escalation_reason", "ai_summary"))]
            params2 = [p for s, p in zip(sets, values) if not s.startswith(("escalation_reason", "ai_summary"))]
            if not sets2 or len(sets2) == len(sets):
                raise
            sql2 = f"UPDATE tickets SET {', '.join(sets2)} WHERE {where}"
            cur = c.execute(sql2, params2 + [ticket_id] + ([tenant_id] if tenant_id is not None else []))
        c.commit()
    return cur.rowcount > 0


def ticket_request_hashes(tenant: str, call_id: str, source: str) -> tuple[str, str]:
    call_hash = hashlib.sha256(json.dumps([tenant, call_id], separators=(',', ':')).encode()).hexdigest()
    return call_hash, hashlib.sha256(json.dumps([call_hash, source], separators=(',', ':')).encode()).hexdigest()


def _require_live_ticket_source(c, tenant: str, call_id: str, source: str) -> None:
    source_hash = ticket_request_hashes(tenant, call_id, source)[1]
    if c.execute('SELECT 1 FROM ticket_request_tombstones WHERE tenant_id=? AND source_hash=?',
                 (tenant, source_hash)).fetchone():
        raise ValueError('ticket request deleted')


def _ticket_deletion_hashes(c, row) -> tuple[str, str]:
    events = c.execute('SELECT event_id FROM call_followup_events WHERE tenant_id=? AND ticket_id=?',
                       (row['tenant_id'], row['id'])).fetchall()
    if len(events) > 1:
        raise ValueError('ambiguous ticket source')
    source = 'event:' + events[0]['event_id'] if events else 'primary'
    call = row['call_id'] or f"manual:{row['id']}:{row['created_at']}"
    return ticket_request_hashes(row['tenant_id'], call, source)


def delete_ticket(ticket_id: int) -> bool:
    """Delete a ticket by id. Returns True if deleted, False if not found."""
    with _ticket_write_txn() as c:
        return _delete_ticket_locked(c, ticket_id)


def _delete_ticket_locked(c, ticket_id: int, *, db_path=None) -> bool:
    """Caller owns BEGIN IMMEDIATE. Never delete through a live dispatch lease."""
    from src.storage.ticket_wa import dispatch_ownership
    with contextlib.ExitStack() as locks:
        ticket = c.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
        if not ticket:
            return False
        intents = c.execute('SELECT id FROM ticket_wa_intents WHERE tenant_id=? AND ticket_id=? ORDER BY id',
                             (ticket['tenant_id'], ticket_id)).fetchall()
        for intent in intents:
            if not locks.enter_context(dispatch_ownership(intent['id'], db_path=db_path)):
                raise ValueError('ticket dispatch in progress')
        call_hash, source_hash = _ticket_deletion_hashes(c, ticket)
        c.execute('INSERT OR IGNORE INTO ticket_request_tombstones(tenant_id,call_hash,source_hash) VALUES (?,?,?)',
                  (ticket['tenant_id'], call_hash, source_hash))
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='relay_outbox'").fetchone():
            events = c.execute('SELECT event_id FROM call_followup_events WHERE tenant_id=? AND ticket_id=?',
                               (ticket['tenant_id'], ticket_id)).fetchall()
            suffix = ':' + events[0]['event_id'].removeprefix('sha256:') if events else ''
            c.execute('DELETE FROM relay_outbox WHERE key=?', (f"ticket:{ticket['call_id']}{suffix}",))
        c.execute('DELETE FROM ticket_manual_call_followups WHERE ticket_id=?', (ticket_id,))
        c.execute('DELETE FROM ticket_wa_intent_events WHERE intent_id IN '
                  '(SELECT id FROM ticket_wa_intents WHERE tenant_id=? AND ticket_id=?)',
                  (ticket['tenant_id'], ticket_id))
        c.execute('DELETE FROM ticket_wa_intents WHERE tenant_id=? AND ticket_id=?', (ticket['tenant_id'], ticket_id))
        rows = c.execute("SELECT tenant_id, call_id, event_id FROM call_followup_events WHERE ticket_id=?",
                         (ticket_id,)).fetchall()
        for row in rows:
            event_id = row['event_id']
            key = event_id if re.fullmatch(r"sha256:[0-9a-f]{64}", event_id) else (
                "sha256:" + hashlib.sha256(event_id.encode("utf-8")).hexdigest())
            c.execute("UPDATE call_followup_events SET event_id=?, slots_json='deleted' "
                      "WHERE tenant_id=? AND call_id=? AND event_id=?",
                      (key, row['tenant_id'], row['call_id'], event_id))
        cur = c.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
        return cur.rowcount > 0
