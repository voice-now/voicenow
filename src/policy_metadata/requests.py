"""Policy metadata — the durable verified deletion-request store.

Part of ``src/policy_metadata``; see ``src/policy_metadata/__init__.py``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.policy_metadata.clock import request_window
from src.policy_metadata.core import PolicyError

REQUEST_SCHEMA = 1


def _request_db() -> Path:
    from src import storage

    return Path(storage.DB_PATH)


def _ensure_request_table(conn: Any) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS data_policy_delete_requests ("
        "tenant_id TEXT PRIMARY KEY, "
        "requested_at TEXT NOT NULL, "
        "verified_by TEXT NOT NULL, "
        "receipt TEXT NOT NULL, "
        "schema_v INTEGER NOT NULL)"
    )


def register_verified_request(*, tenant: str, verified_by: str, receipt: str,
                              db: str | None = None,
                              now: datetime | None = None) -> dict[str, Any]:
    """Catat permintaan hapus TERVERIFIKASI (operator/admin-bound, idempoten).

    Timestamp = jam server saat pencatatan (bukan klaim pemanggil); request
    berulang untuk tenant sama TIDAK me-reset clock (first-write-wins).
    verified_by/receipt kosong atau tenant bukan UUID = ditolak.
    Penyimpanan = SQLite operasional yang sama dengan data tenant (bukan
    dict test-only); tabel dibuat idempoten bila belum ada.
    """
    import re as _re
    import sqlite3 as _sqlite3

    if not _re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", tenant or ""
    ):
        raise PolicyError("tenant harus UUID (bukan 'default'/slug)")
    if not (verified_by or "").strip() or not (receipt or "").strip():
        raise PolicyError("verified_by dan receipt wajib eksplisit (operator-bound)")
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    stamp = base.isoformat(timespec="seconds")
    path = Path(db) if db else _request_db()
    if path.suffix != ".db":
        raise PolicyError("db harus file .db operasional")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = _sqlite3.connect(str(path), timeout=5, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure_request_table(conn)
        row = conn.execute(
            "SELECT requested_at, verified_by, receipt FROM data_policy_delete_requests"
            " WHERE tenant_id=?", (tenant,),
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO data_policy_delete_requests"
                "(tenant_id, requested_at, verified_by, receipt, schema_v)"
                " VALUES (?,?,?,?,?)",
                (tenant, stamp, verified_by.strip(), receipt.strip(), REQUEST_SCHEMA),
            )
            conn.execute("COMMIT")
            return {"tenant": tenant, "requested_at": stamp,
                    "verified_by": verified_by.strip(),
                    "receipt": receipt.strip(), "created": True}
        conn.execute("COMMIT")
        return {"tenant": tenant, "requested_at": row[0],
                "verified_by": row[1], "receipt": row[2], "created": False}
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def get_verified_request(*, tenant: str, db: str | None = None) -> dict[str, Any] | None:
    """Baca request terdaftar; None = belum ada (tak terjadwal)."""
    import re as _re
    import sqlite3 as _sqlite3

    if not _re.fullmatch(
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", tenant or ""
    ):
        return None
    path = Path(db) if db else _request_db()
    if not path.is_file():
        return None
    conn = _sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        try:
            row = conn.execute(
                "SELECT requested_at, verified_by, receipt FROM data_policy_delete_requests"
                " WHERE tenant_id=?", (tenant,),
            ).fetchone()
        except _sqlite3.Error:
            return None
    finally:
        conn.close()
    if row is None:
        return None
    return {"tenant": tenant, "requested_at": row[0],
            "verified_by": row[1], "receipt": row[2]}


def tenant_purge_eligible(*, tenant: str, active: bool,
                          db: str | None = None,
                          now: datetime | None = None) -> dict[str, Any]:
    """DP-R1 guard: akun aktif = tahan; tanpa request terverifikasi = tahan;
    unverified/asing tidak pernah menjadwalkan purge. 30 hari setelah verified
    request = batas MAKSIMUM hapus: verified langsung eligible dalam jendela
    (within_30d_window eligible, boleh dieksekusi operator); due tercapai =
    verified_window_passed eligible; due terlewati = deadline_overdue
    eligible (laporan overdue, tetap boleh dieksekusi)."""
    if active:
        return {"eligible": False, "reason": "account_active"}
    req = get_verified_request(tenant=tenant, db=db)
    if req is None:
        return {"eligible": False, "reason": "no_verified_request"}
    window = request_window(requested_iso=req["requested_at"], now=now)
    if window["invalid"]:
        return {"eligible": False, "reason": "invalid_request_timestamp_hold"}
    if window["within_window"]:
        return {"eligible": True, "reason": "within_30d_window",
                "due": window["due"], "requested_at": window["requested_at"]}
    reason = "deadline_overdue" if window["deadline_overdue"] else "verified_window_passed"
    return {"eligible": True, "reason": reason,
            "due": window["due"], "requested_at": window["requested_at"]}
