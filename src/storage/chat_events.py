"""WhatsApp chat event log used by the dashboard (log/mark/list/summary).

Formerly part of src/storage.py; distinct from src.automation.chat_events,
which runs automation after a reply is sent.
"""

from __future__ import annotations

from .connections import _conn


CHAT_CATEGORIES = ("faq", "booking-intent", "darurat", "keluhan-emosional", "spam", "non-bisnis")
CHAT_STATUSES = ("logged", "replied", "escalated")


def log_chat_event(
    ts: str,
    thread_key: str,
    pengirim: str | None = None,
    preview_text: str | None = None,
    kategori: str = "non-bisnis",
    status: str = "logged",
    outcome: str | None = None,
    tenant_id: str = "default",
) -> int | None:
    """Catat satu event chat WhatsApp. thread_key kosong → no-op (None)."""
    if not thread_key or not ts:
        return None
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO chat_events (ts, thread_key, pengirim, preview_text, kategori, "
            "status, outcome, tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, thread_key, pengirim, preview_text, kategori, status, outcome, tenant_id),
        )
        c.commit()
        return int(cur.lastrowid)


def mark_chat_event(
    event_id: int,
    status: str,
    outcome: str | None = None,
    kategori: str | None = None,
) -> bool:
    """Update status event (logged → replied/escalated) oleh responder CH-06.
    kategori/outcome None = tidak diubah (COALESCE)."""
    if status not in CHAT_STATUSES:
        return False
    with _conn() as c:
        cur = c.execute(
            "UPDATE chat_events SET status = ?, outcome = COALESCE(?, outcome), "
            "kategori = COALESCE(?, kategori) WHERE id = ?",
            (status, outcome, kategori, event_id),
        )
        c.commit()
        return cur.rowcount > 0


def list_chat_events(
    limit: int = 50,
    tenant_id: str = "default",
    kategori: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """Daftar chat terbaru (inbox read-only CH-07). Baru → lama."""
    q = (
        "SELECT id, ts, thread_key, pengirim, preview_text, kategori, status, outcome, tenant_id "
        "FROM chat_events WHERE tenant_id = ?"
    )
    params: list = [tenant_id]
    if kategori:
        q += " AND kategori = ?"
        params.append(kategori)
    if status:
        q += " AND status = ?"
        params.append(status)
    q += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(max(1, int(limit)))
    with _conn() as c:
        return [dict(r) for r in c.execute(q, params).fetchall()]


def chat_events_summary(tenant_id: str = "default", days: int = 7) -> dict:
    """Agregasi funnel kanal chat (gaya analytics_summary) dari chat_events.

    SSOT funnel tetap gabungan: calls (voice) + chat_events (chat) — fungsi ini
    hanya menghasilkan sisi chat.
    """
    cutoff = (
        __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        - __import__("datetime").timedelta(days=days)
    ).isoformat()
    with _conn() as c:
        total = c.execute(
            "SELECT COUNT(*) FROM chat_events WHERE tenant_id = ? AND ts >= ?",
            (tenant_id, cutoff),
        ).fetchone()[0]
        per_kategori = {
            r[0]: int(r[1])
            for r in c.execute(
                "SELECT kategori, COUNT(*) FROM chat_events WHERE tenant_id = ? AND ts >= ? "
                "GROUP BY kategori",
                (tenant_id, cutoff),
            ).fetchall()
        }
        per_status = {
            r[0]: int(r[1])
            for r in c.execute(
                "SELECT status, COUNT(*) FROM chat_events WHERE tenant_id = ? AND ts >= ? "
                "GROUP BY status",
                (tenant_id, cutoff),
            ).fetchall()
        }
        per_hari = [
            {"tanggal": r["tanggal"], "chat": int(r["chat"])}
            for r in c.execute(
                "SELECT substr(ts, 1, 10) AS tanggal, COUNT(*) AS chat FROM chat_events "
                "WHERE tenant_id = ? AND ts >= ? GROUP BY substr(ts, 1, 10) ORDER BY tanggal ASC",
                (tenant_id, cutoff),
            ).fetchall()
        ]
    return {
        "days": days,
        "total_chat": int(total or 0),
        "per_kategori": per_kategori,
        "per_status": per_status,
        "per_hari": per_hari,
    }
