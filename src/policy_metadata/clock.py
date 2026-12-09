"""Policy metadata — the retention clock and its fail-closed decisions.

Part of ``src/policy_metadata``; see ``src/policy_metadata/__init__.py``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from src.policy_metadata.core import (
    DELETION_LEDGER_MIN_DAYS,
    SNAPSHOT_RETENTION_DAYS,
    TECHNICAL_LOG_RETENTION_DAYS,
    TICKETS_POST_VERIFIED_DELETE_DAYS,
    _parse_ts,
)

def _due(request_iso: str | None, *, days: int, now: datetime | None = None) -> str | None:
    start = _parse_ts(request_iso) if request_iso is not None else None
    if start is None:
        return None
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (start + timedelta(days=days)).isoformat(timespec="seconds")


def request_window(*, requested_iso: str, now: datetime | None = None) -> dict[str, Any]:
    """DP-R1 clock: 30 hari setelah verified request = batas MAKSIMUM hapus.

    MAX semantics (CONTROL-04): verified request langsung eligible — request
    now+1 menit/day29/day30 eligible, >30 eligible + overdue flag. future/
    unverified HOLD. within_window True = eligible dalam jendela (belum due,
    boleh dieksekusi operator); eligible True = verified (due tercapai/
    terlewati tetap boleh dieksekusi, dikenai guard lain).
    deadline_overdue True = due terlewati (laporan overdue, tetap eligible).
    Timestamp tak valid/masa depan = HOLD (eligible False, invalid True)."""
    start = _parse_ts(requested_iso)
    if start is None:
        return {"eligible": False, "within_window": False, "deadline_overdue": False,
                "invalid": True, "due": None, "requested_at": requested_iso}
    due = start + timedelta(days=TICKETS_POST_VERIFIED_DELETE_DAYS)
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    due_iso = due.isoformat(timespec="seconds")
    req_iso = start.isoformat(timespec="seconds")
    if base < start:
        return {"eligible": False, "within_window": False, "deadline_overdue": False,
                "invalid": True, "due": due_iso, "requested_at": requested_iso}
    if base <= due:
        return {"eligible": True, "within_window": True, "deadline_overdue": False,
                "invalid": False, "due": due_iso, "requested_at": req_iso}
    return {"eligible": True, "within_window": False,
            "deadline_overdue": True, "invalid": False,
            "due": due_iso, "requested_at": req_iso}


def verified_delete_due(request_iso: str | None, now: datetime | None = None) -> str | None:
    """Tiket/metadata: maks 30 hari sejak timestamp permintaan hapus terverifikasi."""
    return _due(request_iso, days=TICKETS_POST_VERIFIED_DELETE_DAYS, now=now)


def snapshot_retention_due(created_iso: str | None, now: datetime | None = None) -> str | None:
    """Snapshot: 30 hari sejak pembuatan."""
    return _due(created_iso, days=SNAPSHOT_RETENTION_DAYS, now=now)


def technical_log_due(log_iso: str | None, now: datetime | None = None) -> str | None:
    """Log teknis: 14 hari."""
    return _due(log_iso, days=TECHNICAL_LOG_RETENTION_DAYS, now=now)


def ledger_expiry_eligible(first_entry_iso: str | None, now: datetime | None = None) -> bool:
    """Ledger penghapusan dipertahankan MINIMUM 37 hari; timestamp tak valid
    = tidak boleh kedaluwarsa (fail-closed)."""
    first = _parse_ts(first_entry_iso) if first_entry_iso is not None else None
    if first is None:
        return False
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (base - first) >= timedelta(days=DELETION_LEDGER_MIN_DAYS)


def ledger_purge_decision(*, first_entry_iso: str | None,
                          latest_entry_iso: str | None = None,
                          backup_dependency: bool | None = None,
                          coverage_known: bool = True,
                          now: datetime | None = None) -> dict[str, Any]:
    """Keputusan purge ledger yang aman (DP-R2): minimum 37 hari TIDAK cukup
    sendirian — tombstone terbaru dan setiap dependensi backup/replay yang
    masih hidup membuat purge DITAHAN. coverage/dependency tak diketahui =
    HOLD (fail-closed), bukan compact/drop spekulatif."""
    if backup_dependency is None or not coverage_known:
        return {"purge": False, "reason": "unknown_dependency_or_coverage_hold"}
    latest = _parse_ts(latest_entry_iso) if latest_entry_iso is not None else None
    if latest is None:
        return {"purge": False, "reason": "latest_tombstone_unknown_hold"}
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if not ledger_expiry_eligible(first_entry_iso, now=base):
        return {"purge": False, "reason": "min_37d_not_reached"}
    if (base - latest) < timedelta(days=DELETION_LEDGER_MIN_DAYS):
        return {"purge": False, "reason": "recent_tombstone_hold"}
    if backup_dependency:
        return {"purge": False, "reason": "surviving_backup_dependency_hold"}
    return {"purge": True, "reason": "min_37d_and_no_dependency"}
