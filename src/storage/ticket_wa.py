"""N02 — penyimpanan intent pesan WhatsApp tiket (SQLite lokal, additive).

Tiket → keputusan staf (Confirm/Follow-up) → antrean pengiriman via sesi WA
tenant. Tabel dibuat lewat MIGRATIONS (src/storage.py, user_version = 7) dengan
schema di modul ini (pola DQ-02: schema modular, migrasi append-only).

Status transport per intent: pending → sent | failed | unknown. `sent` = klik
kirim WA Web selesai — BUKAN bukti diterima handset. `unknown` tidak pernah
di-resend otomatis (rekonsiliasi = keputusan staf).

Catatan keamanan (Mimosa): SQL selalu literal inline pada tiap execute(),
seluruh nilai eksternal lewat parameter binding (?).
"""
from __future__ import annotations

from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS ticket_wa_intents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    ticket_id INTEGER,
    ticket_call_id TEXT NOT NULL,
    action TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    message TEXT NOT NULL,
    recipient TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    detail TEXT,
    created_by TEXT,
    idempotency_key TEXT NOT NULL,
    clarification INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS twi_idem_idx ON ticket_wa_intents(idempotency_key);
CREATE INDEX IF NOT EXISTS twi_scope_idx ON ticket_wa_intents(tenant_id, ticket_call_id, status);
CREATE TABLE IF NOT EXISTS ticket_wa_intent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intent_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS twie_intent_idx ON ticket_wa_intent_events(intent_id);
"""

# N02/REVIEW-01 (25 Okt 2026) — lease attempt pengiriman (R2): membedakan
# attempt AKTIF (worker memegang kirim) vs abandoned-unknown (worker mati).
# Rekonsiliasi staf ditolak selama lease segar; setelah grace, unknown
# dianggap abandoned dan boleh direkonsiliasi. Tanpa auto-resend.
REVIEW01_SCHEMA = """
ALTER TABLE ticket_wa_intents ADD COLUMN attempt_token TEXT;
ALTER TABLE ticket_wa_intents ADD COLUMN attempt_at TEXT;
PRAGMA user_version = 8;
"""

INTENT_STATUSES = ("pending", "sent", "failed", "unknown")


def attempt_lease_seconds() -> int:
    import os

    try:
        return max(1, int(os.environ.get("N02_ATTEMPT_LEASE_S", "120")))
    except Exception:
        return 120


@contextmanager
def _conn():
    """Lazy connection (pola demo_transcripts) — menghindari circular import
    dengan src.storage yang memuat SCHEMA modul ini lewat MIGRATIONS."""
    from src import storage

    with storage._conn() as c:
        yield c


@contextmanager
def dispatch_ownership(intent_id: int, *, db_path=None):
    """Process-wide exclusion of dispatch and resolve, released on death.

    A live DOM operation cannot be revoked based on heartbeat age. Resolve
    returns conflict while this OS lock is held; abandoned attempts remain
    recoverable after process death and the existing lease expiry.
    The lock identity includes the actual SQLite store, never unlinked.
    """
    import fcntl
    import os
    import stat
    from pathlib import Path
    from src import storage

    store = Path(db_path if db_path is not None else storage.DB_PATH).resolve()
    root = store.parent / (store.name + '.wa-locks')
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        raise RuntimeError('unsafe ticket dispatch lock directory')
    fd = os.open(root / f'{int(intent_id)}.lock',
                 os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    acquired = False
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError('unsafe ticket dispatch lock')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            pass
        yield acquired
    finally:
        os.close(fd)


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


def claim_intent(intent_id: int, revision: int, message: str, attempt_token: str) -> bool:
    """Claim sender (R1/R2): mengikat payload/revision yang DIBACA — revisi yang
    committed di antara select dan claim menolak claim lama (rowcount 0)."""
    now = _now()
    with _conn() as c:
        cur = c.execute(
            "UPDATE ticket_wa_intents SET status = 'unknown', detail = 'mengirim', attempt_token = ?, attempt_at = ?, updated_at = ? WHERE id = ? AND status = 'pending' AND COALESCE(detail,'') != 'privacy_deletion' AND revision = ? AND message = ?",
            (attempt_token, now, now, intent_id, int(revision), message),
        )
        c.commit()
        ok = cur.rowcount > 0
    if ok:
        add_intent_event(intent_id, "attempt", f"attempt_token={attempt_token}")
    return ok


def touch_attempt(intent_id: int, attempt_token: str) -> bool:
    """Heartbeat ownership (REVIEW-02 R2): worker memperbarui attempt_at selama
    ia masih mengirim — grace dihitung dari heartbeat TERAKHIR, bukan claim."""
    with _conn() as c:
        cur = c.execute(
            "UPDATE ticket_wa_intents SET attempt_at = ? WHERE id = ? AND attempt_token = ? AND status = 'unknown'",
            (_now(), intent_id, attempt_token),
        )
        c.commit()
        return cur.rowcount > 0


def intent_owned_by(intent_id: int, attempt_token: str) -> bool:
    """Fence pra-dispatch (REVIEW-02 R2): True bila ownership attempt MASIH
    dipegang token ini — worker mengecek ulang tepat sebelum klik; bila staf
    sudah melepas ownership (resolve), worker membatalkan dispatch."""
    with _conn() as c:
        row = c.execute(
            "SELECT attempt_token FROM ticket_wa_intents WHERE id = ? AND status = 'unknown'",
            (intent_id,),
        ).fetchone()
    return bool(row) and row["attempt_token"] == attempt_token


def complete_attempt(intent_id: int, attempt_token: str, new_status: str,
                     detail: str | None = None, event_kind: str | None = None) -> bool:
    """Tuntaskan attempt yang DIPEGANG token ini (CAS dgn attempt_token): rekonsiliasi
    staf yang menang lebih dulu tidak bisa ditimpa, dan token salah tidak menulis."""
    if new_status not in ("sent", "failed"):
        return False
    now = _now()
    with _conn() as c:
        cur = c.execute(
            "UPDATE ticket_wa_intents SET status = ?, detail = COALESCE(?, detail), attempt_token = NULL, attempt_at = NULL, updated_at = ? WHERE id = ? AND attempt_token = ? AND status = 'unknown'",
            (new_status, detail, now, intent_id, attempt_token),
        )
        c.commit()
        ok = cur.rowcount > 0
    if ok and event_kind:
        add_intent_event(intent_id, event_kind, detail)
    return ok


def set_intent_status(intent_id: int, status: str, detail: str | None = None,
                      event: bool = True, event_kind: str | None = None) -> bool:
    """Transisi status transport. Guard: hanya dari 'pending' — sender tidak
    pernah menyentuh baris yang sudah bukan pending (anti resend/ganda)."""
    if status not in INTENT_STATUSES:
        return False
    with _conn() as c:
        cur = c.execute(
            "UPDATE ticket_wa_intents SET status = ?, detail = COALESCE(?, detail), updated_at = ? WHERE id = ? AND status = 'pending'",
            (status, detail, _now(), intent_id),
        )
        c.commit()
        ok = cur.rowcount > 0
    if ok and event:
        add_intent_event(intent_id, event_kind or status, detail)
    return ok


def complete_intent(intent_id: int, expected_status: str, new_status: str,
                    detail: str | None = None, event_kind: str | None = None) -> bool:
    """Transisi hasil kirim milik sender (unknown → sent/failed) dgn guard
    status-harap: rekonsiliasi staf di antara percobaan TIDAK ditimpa."""
    if new_status not in INTENT_STATUSES or new_status == "pending":
        return False
    with _conn() as c:
        cur = c.execute(
            "UPDATE ticket_wa_intents SET status = ?, detail = COALESCE(?, detail), updated_at = ? WHERE id = ? AND status = ?",
            (new_status, detail, _now(), intent_id, expected_status),
        )
        c.commit()
        ok = cur.rowcount > 0
    if ok and event_kind:
        add_intent_event(intent_id, event_kind, detail)
    return ok


def hold_before_submit(intent_id: int, attempt_token: str) -> None:
    """Only after a known pre-submit refusal. Ambiguous outcomes retain the attempt."""
    with _conn() as c, c:
        c.execute("UPDATE ticket_wa_intents SET status='pending',detail='actor_unavailable',attempt_token=NULL,"
                  "attempt_at=NULL,updated_at=? WHERE id=? AND attempt_token=? AND status='unknown' AND detail='mengirim'",
                  (_now(),intent_id,attempt_token))


def revise_intent(intent_id: int, message: str, *, actor: str | None = None) -> dict | None:
    """Revisi isi saat masih pending (revision+1, event 'revised')."""
    with _conn() as c:
        cur = c.execute(
            "UPDATE ticket_wa_intents SET message = ?, created_by=coalesce(?,created_by), revision = revision + 1, updated_at = ? WHERE id = ? AND status = 'pending' AND idempotency_key NOT LIKE 'promise:%'",
            (message, actor, _now(), intent_id),
        )
        c.commit()
        if cur.rowcount == 0:
            return None
    add_intent_event(intent_id, "revised")
    return get_intent(intent_id)


def resolve_intent(intent_id: int, tenant_id: str, outcome: str, note: str | None = None) -> dict | None:
    """Rekonsiliasi staf utk unknown/failed. outcome sent|failed. TERMINAL
    sekali: intent yang sudah pernah di-resolve tidak bisa di-resolve lagi.
    R2: intent unknown dengan attempt AKTIF (lease segar) DITOLAK — worker
    mungkin masih mengirim; setelah grace (abandoned) boleh direkonsiliasi."""
    with dispatch_ownership(intent_id) as owned:
        if not owned:
            return None
        if outcome not in ("sent", "failed"):
            return None
        if any(e["kind"] == "resolved" for e in list_intent_events(intent_id, limit=50)):
            return None
        with _conn() as c:
            row = c.execute(
                "SELECT id, tenant_id, ticket_id, ticket_call_id, action, revision, message, recipient, status, detail, created_by, idempotency_key, clarification, attempt_token, attempt_at, created_at, updated_at FROM ticket_wa_intents WHERE id = ? AND tenant_id = ?",
                (intent_id, tenant_id),
            ).fetchone()
        if row is None or row["detail"] == "privacy_deletion":
            return None
        if row["status"] == "unknown" and row["attempt_token"]:
            import datetime

            try:
                started = datetime.datetime.fromisoformat(str(row["attempt_at"]))
                age = (datetime.datetime.now(datetime.UTC) - started).total_seconds()
            except Exception:
                age = None
            if age is None or age < attempt_lease_seconds():
                return None  # attempt masih dianggap hidup — jangan buka pengiriman kedua
        stamp = _now()  # observed snapshot may become stale before BEGIN
        with _conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute(
                "UPDATE ticket_wa_intents SET status = ?, detail = ?, attempt_token = NULL, "
                "attempt_at = NULL, updated_at = ? WHERE id = ? AND tenant_id = ? "
                "AND status = ? AND status IN ('unknown','failed') "
                "AND attempt_token IS ? AND attempt_at IS ? "
                "AND NOT EXISTS (SELECT 1 FROM ticket_wa_intent_events WHERE intent_id = ? AND kind = 'resolved')",
                (outcome, note, stamp, intent_id, tenant_id, row['status'],
                 row['attempt_token'], row['attempt_at'], intent_id),
            )
            if cur.rowcount == 0:
                c.rollback()
                return None
            c.execute(
                "INSERT INTO ticket_wa_intent_events (intent_id, ts, kind, detail) VALUES (?, ?, 'resolved', ?)",
                (intent_id, stamp, outcome + (f" · {note}" if note else "")),
            )
            c.commit()
        return get_intent(intent_id, tenant_id)


def list_intent_events(intent_id: int, limit: int = 50) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT id, intent_id, ts, kind, detail FROM ticket_wa_intent_events WHERE intent_id = ? ORDER BY id DESC LIMIT ?",
            (intent_id, max(1, int(limit))),
        ).fetchall()
    return [dict(r) for r in rows]


def resolve_ticket_status(tenant_id: str, ticket_call_id: str, status: str,
                          *, ticket_id: int | None = None) -> int | None:
    """Naikkan status tiket LOKAL (host/container punya salinannya masing-masing).
    Return id tiket, None bila tidak ada."""
    with _conn() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute(
            "SELECT id FROM tickets WHERE tenant_id = ? AND call_id = ? AND (? IS NULL OR id = ?) LIMIT 2",
            (tenant_id, ticket_call_id, ticket_id, ticket_id),
        ).fetchall()
        if len(rows) != 1:
            return None
        row = rows[0]
        c.execute(
            "UPDATE tickets SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, int(row["id"])),
        )
        c.commit()
        return int(row["id"])


def get_ticket_by_call(tenant_id: str, ticket_call_id: str) -> dict | None:
    """Tiket LOKAL milik (tenant, call_id) — addressing container by call_id
    (id tiket host ≠ id tiket container, kontrak contracts.md §1)."""
    with _conn() as c:
        rows = c.execute(
            "SELECT id, vertical, call_id, created_at, updated_at, slots_json, status, notes, tenant_id FROM tickets WHERE tenant_id = ? AND call_id = ? LIMIT 2",
            (tenant_id, ticket_call_id),
        ).fetchall()
    return dict(rows[0]) if len(rows) == 1 else None


def get_ticket_by_source(tenant_id: str, call_id: str, source: str | None = None) -> dict | None:
    """Resolve the same request on host/container, whose numeric ids differ.

    A legacy call-only request still requires exactly one ticket. A primary
    ticket excludes identified follow-ups; ambiguous legacy rows stay closed.
    """
    if source is None:
        return get_ticket_by_call(tenant_id, call_id)
    with _conn() as c:
        if source == 'primary':
            rows = c.execute('''SELECT t.* FROM tickets t WHERE t.tenant_id=? AND t.call_id=?
                AND NOT EXISTS (SELECT 1 FROM call_followup_events e WHERE e.tenant_id=t.tenant_id
                    AND e.call_id=t.call_id AND e.ticket_id=t.id) LIMIT 2''', (tenant_id, call_id)).fetchall()
        elif source.startswith('event:sha256:'):
            rows = c.execute('''SELECT t.* FROM tickets t JOIN call_followup_events e
                ON e.tenant_id=t.tenant_id AND e.call_id=t.call_id AND e.ticket_id=t.id
                WHERE t.tenant_id=? AND t.call_id=? AND e.event_id=? LIMIT 2''',
                (tenant_id, call_id, source[len('event:'):])).fetchall()
        else:
            return None
    return dict(rows[0]) if len(rows) == 1 else None


def ticket_source(tenant_id: str, call_id: str, ticket_id: int) -> str:
    with _conn() as c:
        rows = c.execute('''SELECT event_id FROM call_followup_events
            WHERE tenant_id=? AND call_id=? AND ticket_id=? LIMIT 2''',
            (tenant_id, call_id, ticket_id)).fetchall()
    source = 'event:' + rows[0]['event_id'] if len(rows) == 1 else 'primary'
    ticket = get_ticket_by_source(tenant_id, call_id, source)
    if len(rows) > 1 or not ticket or ticket['id'] != ticket_id:
        raise ValueError('ticket source missing or ambiguous')
    return source
