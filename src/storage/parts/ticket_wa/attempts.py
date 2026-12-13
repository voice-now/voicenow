"""Ticket WhatsApp store — attempt lifecycle and staff reconciliation.

Part of the :mod:`src.storage.ticket_wa` split; the facade re-exports every name here.
"""
from __future__ import annotations

from src.storage.parts.ticket_wa.schema import (
    INTENT_STATUSES,
    _conn,
    attempt_lease_seconds,
    dispatch_ownership,
)

from src.storage.parts.ticket_wa.intents import _now, add_intent_event, get_intent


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
