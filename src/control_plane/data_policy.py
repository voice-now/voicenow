"""CONTROL-04 — canonical CP deletion authority + MAX 30-day clock.

Contract: data-runtime04 interface (module src.control_plane.data_policy).
Canonical provenance = public.tenants(id, owner_id, status) in the control
plane PostgreSQL via existing transport (src.control_plane.db psql /
psql_service subprocess); no new PG client/framework, no SQLite canonical
copy, no fallback bool authority.

- register_verified_deletion(*, tenant, owner_id, verified_by, receipt):
  keyword-only UUID-safe SQL (validated UUID literals, single-quoted after
  validation — no parameter interpolation of raw input); canonical tenant
  must exist, owner_id must equal the tenant's canonical owner (exact value
  binding); active/suspended/draft/... non-deleted rows refuse (only
  existing real enum 'deleted' proceeds); first-write-wins idempotent
  (re-register returns the stored server-clock record); server clock =
  now() at INSERT time (no timestamp input, no backdate path).
- read_deletion_authority(*, tenant): keyword-only; returns the actual
  canonical dict {tenant_id, owner_id, verified_at, deadline_at,
  deadline_overdue, eligible} — never a bool fallback. Missing/foreign/
  active/suspended/unknown/DB-outage = HOLD dict (eligible False + reason),
  raised as PermissionError/ValueError/RuntimeError per contract errors.
- Clock (shared with policy_metadata MAX semantics): eligibility starts
  after verification within window (request now+1min eligible, day29/day30
  eligible, >30 eligible + overdue flag); future/unverified/active/foreign
  HOLD. verified_at + 30 days = deadline_at (MAX, not minimum).
- Operator context: protected standalone CLI (register-request, authority)
  — explicit existing service/operator authority via psql_service transport,
  never customer JWT; no public mutation route.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

from src.control_plane import db as _db

MAX_DAYS = 30

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)

# Existing real tenant lifecycle enum (public.tenants status check).
# Only 'deleted' authorises purge; nothing invented (no closed/inactive).
ELIGIBLE_STATUS = ("deleted",)
HOLD_STATUSES = (
    "draft",
    "provisioning",
    "awaiting_qr",
    "active",
    "suspended",
    "expired",
)


class DataPolicyError(RuntimeError):
    """Canonical request/authority refused or unreachable (HOLD)."""


def _uuid(value: object, *, field: str) -> str:
    text = str(value or "").strip().lower()
    if not _UUID_RE.fullmatch(text):
        raise ValueError(f"{field} harus UUID")
    return text


def _nonblank(value: object, *, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} wajib eksplisit")
    return text


def _parse_ts(value: str) -> datetime:
    dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def policy_deadline(*, verified_at: datetime,
                    now: datetime | None = None) -> dict[str, Any]:
    """MAX clock shared with policy_metadata.request_window.

    verified eligible deleted: eligibility starts at verification (now+1min
    eligible), deadline = verified_at + 30 days (MAX). Past deadline stays
    eligible with overdue flag. Future verified_at = HOLD.
    """
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if verified_at.tzinfo is None:
        verified_at = verified_at.replace(tzinfo=timezone.utc)
    deadline = verified_at + timedelta(days=MAX_DAYS)
    if base < verified_at:
        return {"eligible": False, "deadline_overdue": False,
                "deadline_at": deadline.isoformat(timespec="seconds"),
                "reason": "future_verified_timestamp_hold"}
    overdue = base > deadline
    return {"eligible": True, "deadline_overdue": overdue,
            "deadline_at": deadline.isoformat(timespec="seconds"),
            "reason": "deadline_overdue" if overdue else "verified_within_max_window"}


def _binding_snapshot_sql(tenant_id: str) -> str:
    """Single coherent canonical+request JOIN statement (shared snapshot)."""
    return (
        f"SELECT t.owner_id::text || '|' || t.status || '|' ||"
        f" COALESCE(r.owner_id::text, '') || '|' ||"
        f" COALESCE(r.requested_at::text, '')"
        f" FROM public.tenants t LEFT JOIN"
        f" public.data_policy_delete_requests r"
        f" ON r.tenant_id = t.id WHERE t.id='{tenant_id}'"
    )


def _binding_snapshot(tenant_id: str) -> tuple[str, str, str, str]:
    """Read (canonical owner, canonical status, stored owner, stored ts).

    ONE existing-transport statement: the mismatch decision cannot straddle
    an owner change between two reads. Raises DataPolicyError on
    missing/foreign/outage (HOLD before any mutation).
    """
    try:
        snap = _db.psql_service(_binding_snapshot_sql(tenant_id)).strip()
    except RuntimeError as e:
        raise DataPolicyError(
            f"canonical/request store unreachable — HOLD: {e}") from e
    canon_owner, canon_status, stored_owner, stored_ts = "", "", "", ""
    for raw in snap.splitlines():
        head, sep, tail = raw.partition("|")
        if sep and _UUID_RE.fullmatch(head.strip()):
            canon_owner = head
            canon_status, _, stored = tail.partition("|")
            stored_owner, _, stored_ts = stored.partition("|")
            break
    if not _UUID_RE.fullmatch(canon_owner.strip()):
        raise DataPolicyError("unknown tenant — HOLD")
    return (canon_owner.strip().lower(), canon_status.strip().lower(),
            stored_owner.strip().lower(), stored_ts.strip())


def register_verified_deletion(*, tenant: str, owner_id: str,
                               verified_by: str, receipt: str) -> dict[str, Any]:
    """Register a verified deletion request (protected operator only).

    Keyword-only; returns dict {tenant_id, owner_id, verified_at,
    deadline_at, created}. Idempotent first-record (re-register returns the
    stored server-clock row). Invalid owner, missing/foreign tenant,
    non-deleted status, or blank audit fields refuse before mutation.
    """
    tenant_id = _uuid(tenant, field="tenant")
    expected_owner = _uuid(owner_id, field="owner_id")
    auditor = _nonblank(verified_by, field="verified_by")
    voucher = _nonblank(receipt, field="receipt")

    audit = voucher.replace("'", "''")
    who = auditor.replace("'", "''")
    # Coherent binding snapshot: canonical tenant row and stored request
    # row are read under one existing-transport statement so the
    # mismatch decision cannot straddle an owner change. register refuses
    # to reinterpret a stored request bound to a different owner.
    canon_owner, canon_status, stored_owner, stored_ts = _binding_snapshot(
        tenant_id)
    if expected_owner != canon_owner:
        raise PermissionError("owner binding mismatch — HOLD")
    if canon_status not in ELIGIBLE_STATUS:
        if canon_status in HOLD_STATUSES:
            raise PermissionError(
                f"status kanonis {canon_status} bukan deleted — HOLD")
        raise PermissionError(
            f"status kanonis tak dikenal ({canon_status}) — HOLD")
    if stored_ts:
        # A durable stored request exists: it must be bound to the same
        # current canonical owner, else HOLD — never reuse an old
        # verification for a new owner.
        if stored_owner != canon_owner:
            raise PermissionError("owner binding mismatch — HOLD")
        verified = _parse_ts(stored_ts)
        clock = policy_deadline(verified_at=verified)
        return {"tenant_id": tenant_id, "owner_id": canon_owner,
                "verified_at": verified.isoformat(timespec="seconds"),
                "deadline_at": clock["deadline_at"], "created": False}
    try:
        stored = _db.psql_service(
            f"INSERT INTO public.data_policy_delete_requests"
            f"(tenant_id, owner_id, verified_by, receipt) VALUES "
            f"('{tenant_id}', '{expected_owner}', '{who}', '{audit}')"
            f" ON CONFLICT (tenant_id) DO NOTHING"
            f" RETURNING requested_at::text"
        ).strip()
    except RuntimeError as e:
        raise DataPolicyError(f"request store write refused — HOLD: {e}") from e
    stored_line = ""
    for raw in stored.splitlines():
        if raw.strip() and " " in raw.strip():
            stored_line = raw.strip()
            break
    if not stored_line:
        # Lost insert race: read the winner's server-clock record.
        return register_verified_deletion(
            tenant=tenant_id, owner_id=expected_owner,
            verified_by=auditor, receipt=voucher)
    verified = _parse_ts(stored_line)
    clock = policy_deadline(verified_at=verified)
    return {"tenant_id": tenant_id, "owner_id": expected_owner,
            "verified_at": verified.isoformat(timespec="seconds"),
            "deadline_at": clock["deadline_at"], "created": True}


def read_deletion_authority(*, tenant: str,
                            now: datetime | None = None) -> dict[str, Any]:
    """Read actual canonical deletion authority dict (never bool fallback).

    eligible True only for canonical deleted + durable verified request with
    the same owner. Missing/foreign/active/suspended/unknown/outage HOLD
    (eligible False + reason).
    """
    try:
        tenant_id = _uuid(tenant, field="tenant")
    except ValueError:
        return {"tenant_id": str(tenant), "owner_id": None, "verified_at": None,
                "deadline_at": None, "deadline_overdue": False,
                "eligible": False, "reason": "invalid_tenant_hold"}
    try:
        # ONE coherent snapshot: the owner/status/eligibility decision never
        # straddles two reads, so an owner or status change between reads
        # cannot yield stale eligible True.
        canon_owner, canon_status, req_owner, requested = _binding_snapshot(
            tenant_id)
    except DataPolicyError as e:
        return {"tenant_id": tenant_id, "owner_id": None, "verified_at": None,
                "deadline_at": None, "deadline_overdue": False,
                "eligible": False, "reason": str(e)}
    if not requested:
        return {"tenant_id": tenant_id, "owner_id": canon_owner,
                "verified_at": None, "deadline_at": None,
                "deadline_overdue": False, "eligible": False,
                "reason": "no_verified_request"}
    if req_owner != canon_owner:
        return {"tenant_id": tenant_id, "owner_id": canon_owner,
                "verified_at": None, "deadline_at": None,
                "deadline_overdue": False, "eligible": False,
                "reason": "owner binding mismatch — HOLD"}
    if canon_status not in ELIGIBLE_STATUS:
        return {"tenant_id": tenant_id, "owner_id": canon_owner,
                "verified_at": requested, "deadline_at": None,
                "deadline_overdue": False, "eligible": False,
                "reason": f"status kanonis {canon_status} bukan deleted — HOLD"}
    try:
        verified = _parse_ts(requested)
    except ValueError:
        return {"tenant_id": tenant_id, "owner_id": canon_owner,
                "verified_at": requested, "deadline_at": None,
                "deadline_overdue": False, "eligible": False,
                "reason": "invalid_request_timestamp_hold"}
    clock = policy_deadline(verified_at=verified, now=now)
    if not clock["eligible"]:
        return {"tenant_id": tenant_id, "owner_id": canon_owner,
                "verified_at": verified.isoformat(timespec="seconds"),
                "deadline_at": clock["deadline_at"], "deadline_overdue": False,
                "eligible": False, "reason": clock["reason"]}
    return {"tenant_id": tenant_id, "owner_id": canon_owner,
            "verified_at": verified.isoformat(timespec="seconds"),
            "deadline_at": clock["deadline_at"],
            "deadline_overdue": clock["deadline_overdue"],
            "eligible": True, "reason": clock["reason"]}


def _cmd_register(a: argparse.Namespace) -> int:
    try:
        rec = register_verified_deletion(
            tenant=a.tenant, owner_id=a.owner_id,
            verified_by=a.verified_by, receipt=a.receipt)
    except (ValueError, PermissionError, DataPolicyError) as e:
        print(json.dumps({"status": "aborted", "error": type(e).__name__,
                          "message": str(e)}, ensure_ascii=False))
        print(f"[data-policy] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    print(json.dumps({"status": "registered", **rec}, ensure_ascii=False))
    return 0


def _cmd_authority(a: argparse.Namespace) -> int:
    verdict = read_deletion_authority(tenant=a.tenant)
    print(json.dumps(verdict, ensure_ascii=False))
    return 0 if verdict["eligible"] else 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m src.control_plane.data_policy",
        description="CONTROL-04 canonical CP deletion authority (protected operator)")
    sub = p.add_subparsers(dest="cmd", required=True)
    rr = sub.add_parser("register-request",
                        help="register verified deletion request (operator, server clock)")
    rr.add_argument("--tenant", required=True, help="UUID tenant kanonis")
    rr.add_argument("--owner-id", required=True, help="UUID owner kanonis (exact binding)")
    rr.add_argument("--verified-by", required=True, help="identitas audit operator proteksi")
    rr.add_argument("--receipt", required=True, help="receipt audit request terverifikasi")
    rr.set_defaults(func=_cmd_register)
    au = sub.add_parser("authority", help="read canonical deletion authority dict (read-only)")
    au.add_argument("--tenant", required=True, help="UUID tenant kanonis")
    au.set_defaults(func=_cmd_authority)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
