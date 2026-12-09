"""Ticket WhatsApp store — intent reads and the atomic enqueue transaction.

Part of ``src/storage/ticket_wa.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

from src.storage.ticket_wa import _conn  # shared namespace, loaded before this part


def _now() -> str:
    import datetime

    # UTC-aware: konsisten dgn tickets.created_at (CURRENT_TIMESTAMP = UTC);
    # offset eksplisit agar Date JS mem-parse tanpa geser zona.
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def _intent_row_to_dict(row) -> dict:
    return {
        "id": row["id"], "tenant_id": row["tenant_id"], "ticket_id": row["ticket_id"],
        "ticket_call_id": row["ticket_call_id"], "action": row["action"],
        "revision": row["revision"], "message": row["message"],
        "recipient": row["recipient"], "status": row["status"], "detail": row["detail"],
        "created_by": row["created_by"], "idempotency_key": row["idempotency_key"],
        "clarification": bool(row["clarification"]),
        "attempt_token": row["attempt_token"], "attempt_at": row["attempt_at"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def add_intent_event(intent_id: int, kind: str, detail: str | None = None) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO ticket_wa_intent_events (intent_id, ts, kind, detail) "
            "SELECT id, ?, ?, ? FROM ticket_wa_intents WHERE id = ? AND COALESCE(detail,'') != 'privacy_deletion'",
            (_now(), kind, detail, intent_id),
        )
        c.commit()


def insert_intent(
    tenant_id: str,
    ticket_id: int | None,
    ticket_call_id: str,
    action: str,
    message: str,
    recipient: str,
    idempotency_key: str,
    created_by: str | None = None,
    revision: int = 1,
    clarification: bool = False,
) -> int:
    now = _now()
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO ticket_wa_intents (tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, idempotency_key, created_by, clarification, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
            (tenant_id, ticket_id, ticket_call_id, action, max(1, int(revision)), message,
             recipient, idempotency_key, created_by, 1 if clarification else 0, now, now),
        )
        c.commit()
        intent_id = int(cur.lastrowid)
    add_intent_event(intent_id, "created")
    return intent_id


def get_intent_by_idempotency_key(key: str) -> dict | None:
    with _conn() as c:
        row = c.execute(
            "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
    return _intent_row_to_dict(row) if row else None


def get_intent(intent_id: int, tenant_id: str | None = None) -> dict | None:
    with _conn() as c:
        if tenant_id is None:
            row = c.execute(
                "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE id = ?",
                (intent_id,),
            ).fetchone()
        else:
            row = c.execute(
                "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE id = ? AND tenant_id = ?",
                (intent_id, tenant_id),
            ).fetchone()
    return _intent_row_to_dict(row) if row else None


def get_active_intent(tenant_id: str, ticket_call_id: str, action: str) -> dict | None:
    with _conn() as c:
        row = c.execute(
            "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE tenant_id = ? AND ticket_call_id = ? AND action = ? AND status IN ('pending','unknown') ORDER BY id DESC LIMIT 1",
            (tenant_id, ticket_call_id, action),
        ).fetchone()
    return _intent_row_to_dict(row) if row else None


def list_intents(tenant_id: str, ticket_call_id: str, limit: int = 50,
                 *, ticket_id: int | None = None) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE tenant_id = ? AND ticket_call_id = ? AND (? IS NULL OR ticket_id = ?) ORDER BY id DESC LIMIT ?",
            (tenant_id, ticket_call_id, ticket_id, ticket_id, max(1, int(limit))),
        ).fetchall()
    return [_intent_row_to_dict(r) for r in rows]


def list_pending_intents(tenant_id: str, limit: int = 5) -> list[dict]:
    """Antrean sender: pending saja. unknown TIDAK diproses ulang (anti-ganda)."""
    with _conn() as c:
        rows = c.execute(
            "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE tenant_id = ? AND status = 'pending' AND COALESCE(detail,'') != 'privacy_deletion' ORDER BY id ASC LIMIT ?",
            (tenant_id, max(1, int(limit))),
        ).fetchall()
    return [_intent_row_to_dict(r) for r in rows]


def _atomic_conn():
    """Koneksi khusus transaksi atomik (REVIEW-01 R1): isolation_level=None
    agar BEGIN IMMEDIATE bisa dikontrol manual — menyeragamkan guard
    active-intent + idempotency + revision dalam SATU serialisasi writer."""
    import sqlite3

    from src import storage

    storage.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(storage.DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.isolation_level = None  # autocommit off; BEGIN/COMMIT manual
    return conn


def enqueue_intent(
    tenant_id: str,
    ticket_id: int | None,
    ticket_call_id: str,
    action: str,
    message: str,
    recipient: str,
    idempotency_key: str,
    created_by: str | None = None,
    clarification: bool = False,
) -> tuple[dict | None, bool, dict | None, str | None]:
    """Enqueue atomik (R1): guard intent-aktif + idempotency + revision dalam
    SATU transaksi BEGIN IMMEDIATE — dua request sinkron tidak mungkin sama-sama
    meloloskan guard.

    Return (intent, duplicate, conflict_active, error):
    - intent + duplicate=False → baris baru dibuat.
    - intent + duplicate=True  → token sama (retry identik) → intent lama.
    - None, False, conflict    → intent aktif lain (pemanggil menjawab 409).
    - None, False, None, err   → err='idempotency_key_conflict' (token milik
      baris tenant/tiket lain).
    """
    import sqlite3

    with _atomic_conn() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            if ticket_id is not None and not conn.execute(
                    'SELECT 1 FROM tickets WHERE id=? AND tenant_id=? AND call_id=?',
                    (ticket_id, tenant_id, ticket_call_id)).fetchone():
                conn.execute('ROLLBACK')
                return None, False, None, 'ticket_not_found'
            row = conn.execute(
                "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if row is not None:
                # REVIEW-02 R4b: identity retry mengikat ACTION juga — key yang
                # sama utk action berbeda = mismatch (409), bukan duplicate;
                # duplicate tidak boleh membawa transisi bisnis request lain.
                if (row["tenant_id"] == tenant_id and row["ticket_call_id"] == ticket_call_id
                        and row['ticket_id'] == ticket_id):
                    if row["action"] != action:
                        conn.execute("ROLLBACK")
                        return None, False, None, "idempotency_key_conflict"
                    conn.execute("COMMIT")
                    return _intent_row_to_dict(row), True, None, None
                conn.execute("ROLLBACK")
                return None, False, None, "idempotency_key_conflict"
            active = conn.execute(
                "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE tenant_id = ? AND ticket_call_id = ? AND action = ? AND (ticket_id IS ? OR ticket_id IS NULL OR ? IS NULL) AND status IN ('pending','unknown') ORDER BY id DESC LIMIT 1",
                (tenant_id, ticket_call_id, action, ticket_id, ticket_id),
            ).fetchone()
            if active is not None:
                conn.execute("COMMIT")
                return None, False, _intent_row_to_dict(active), None
            prior = conn.execute(
                "SELECT COUNT(*) AS n FROM ticket_wa_intents WHERE tenant_id = ? AND ticket_call_id = ? AND action = ? AND ticket_id IS ?",
                (tenant_id, ticket_call_id, action, ticket_id),
            ).fetchone()
            revision = int(prior["n"]) + 1
            now = _now()
            cur = conn.execute(
                "INSERT INTO ticket_wa_intents (tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, idempotency_key, created_by, clarification, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
                (tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient,
                 idempotency_key, created_by, 1 if clarification else 0, now, now),
            )
            intent_id = int(cur.lastrowid)
            conn.execute("COMMIT")
        except sqlite3.IntegrityError:
            # Same-token race yang lolos di luar BEGIN IMMEDIATE (tak mungkin di
            # SQLite single-writer, tapi tetap aman): pemenang insert → duplicate.
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            row = conn.execute(
                "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if (row is not None and row["tenant_id"] == tenant_id and row["ticket_call_id"] == ticket_call_id
                    and row['ticket_id'] == ticket_id and row['action'] == action):
                return _intent_row_to_dict(row), True, None, None
            return None, False, None, "idempotency_key_conflict"
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
    add_intent_event(intent_id, "created")
    intent = get_intent(intent_id, tenant_id)
    # A privacy deletion may win immediately after COMMIT. Do not fabricate
    # a queued result or return an unusable success payload to the caller.
    return intent, False, None, None if intent else 'ticket_not_found'
