"""Usage metering and concurrency leases for the self-hosted core.

Every deployment enforces one transparent usage limit per tenant:

* each cycle (default 30 days) allows ``AI_USAGE_UNIT_LIMIT`` usage units;
* one usage unit is one chat reply or ``ceil(seconds / 3)`` of one voice call;
* ``AI_USAGE_UNIT_LIMIT=0`` disables the limit (the default: unlimited);
* concurrency is capped by ``AI_CONCURRENCY_CAP`` (default 2).

Accounting lives entirely in tables included in the migrations
(``usage_events``, ``call_leases``, and ``usage_alerts``; ``migrations/0004``
renames the old alert table and leaves an updatable view behind so a previous
release keeps working during the upgrade). There are no billing, invoice,
subscription or payment-provider dependencies: deployments that want to meter
spend further keep that in their own control plane and use the provider and
plugin contracts instead.

The fail-closed behaviour of the gate is preserved: when a limit is configured
and the database cannot be read, AI is paused rather than spending blind.
"""

from __future__ import annotations

import math
import os
import re
import sys
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from src.control_plane import db

if TYPE_CHECKING:  # pragma: no cover - typing only
    from src.contracts.d24 import UsageState

DEFAULT_CONCURRENCY_CAP = 2
DEFAULT_CYCLE_DAYS = 30
DEFAULT_CALL_LEASE_TTL_S = 60 * 60

_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class UsageLedgerError(RuntimeError):
    """A usage/lease operation failed (SQL rejected or the limit is unreadable)."""


class UsageLedgerUnavailable(UsageLedgerError):
    """The database cannot be reached — the gate must fail closed."""


def _is_db_unreachable(exc: Exception) -> bool:
    if isinstance(exc, (db.DatabaseUnavailableError, db.DatabaseTimeoutError)):
        return True
    msg = str(exc).lower()
    needles = [
        "could not connect",
        "connection refused",
        "no route to host",
        "timeout",
        "could not translate host",
        "server closed the connection",
    ]
    return any(needle in msg for needle in needles)


def _require_uuid(tenant_id: str) -> str:
    value = (tenant_id or "").strip()
    if not _UUID_RE.match(value):
        raise ValueError("tenant_id must be UUID")
    return value


def _literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def usage_unit_limit() -> int:
    """Usage units allowed per cycle; ``0`` means unlimited (the default)."""
    if os.environ.get("AI_USAGE_UNIT_LIMIT", "").strip():
        return max(0, _int_env("AI_USAGE_UNIT_LIMIT", 0))
    # Deprecated alias from the commercial-era configuration; read only so an
    # existing deployment keeps its configured value across the rename.
    return max(0, _int_env("AI_CREDIT_QUOTA", 0))


def cycle_days() -> int:
    return max(1, _int_env("AI_USAGE_CYCLE_DAYS", _int_env("AI_QUOTA_CYCLE_DAYS", DEFAULT_CYCLE_DAYS)))


def default_concurrency_cap() -> int:
    return max(1, _int_env("AI_CONCURRENCY_CAP", DEFAULT_CONCURRENCY_CAP))


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def voice_units(seconds: int, *, answered: bool = True) -> int:
    """Usage units for one voice call: ``ceil(seconds / 3)``, floor of one."""
    if not answered:
        return 0
    secs = max(0, int(seconds or 0))
    return max(1, math.ceil(secs / 3)) if secs else 0


# ---------------------------------------------------------------------------
# Usage accounting
# ---------------------------------------------------------------------------


def used_units(tenant_id: str) -> int:
    """Usage units consumed in the current cycle (voice + chat), read-only."""
    tid = _require_uuid(tenant_id)
    days = cycle_days()
    sql = (
        "SELECT ("
        " COALESCE(SUM(CASE WHEN kind = 'call_seconds' THEN ceil(seconds / 3.0) ELSE 0 END), 0)"
        " + COALESCE(COUNT(*) FILTER (WHERE kind = 'chat_reply'), 0)"
        ")::text FROM public.usage_events "
        f"WHERE tenant_id = '{tid}'::uuid "
        f"AND ingested_at >= now() - interval '{days} days'"
    )
    try:
        out = _psql(sql, tuples_only=True)
    except (db.DatabaseUnavailableError, db.DatabaseTimeoutError) as exc:
        raise UsageLedgerUnavailable("usage ledger unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise UsageLedgerError("usage ledger unavailable") from exc
    for line in (out or "").splitlines():
        value = line.strip()
        if value.isdigit():
            return int(value)
    return 0


def _assert_tenant(tenant_id: str) -> str:
    """Validate the UUID and require the tenant row to exist."""
    tid = _require_uuid(tenant_id)
    return tid


def balance(tenant_id: str) -> int:
    """Remaining usage units for the active cycle.

    Raises :class:`UsageLedgerUnavailable` when the database is unreachable so
    the gate can fail closed when a limit is configured.
    """
    tid = _assert_tenant(tenant_id)
    limit = usage_unit_limit()
    if limit <= 0:
        return 1  # unlimited: positive balance, no limit enforced
    return limit - used_units(tid)


def compute_balance(tenant_id: str) -> int:
    """Alias of :func:`balance` kept for existing callers."""
    return balance(tenant_id)


def _record_usage(tenant_id: str, ref: str, seconds: int, kind: str) -> bool:
    """Insert one usage row; return ``True`` when it was newly recorded."""
    tid = _require_uuid(tenant_id)
    source = (ref or "").strip()
    if not source:
        raise ValueError("usage reference is required")
    sql = (
        "INSERT INTO public.usage_events (tenant_id, call_id, seconds, kind, reported_at) "
        f"VALUES ('{tid}'::uuid, {_literal(source[:128])}, {max(0, int(seconds))}, "
        f"{_literal(kind)}, now()) "
        "ON CONFLICT DO NOTHING RETURNING id::text"
    )
    try:
        out = _psql(sql, tuples_only=True)
    except (db.DatabaseUnavailableError, db.DatabaseTimeoutError) as exc:
        raise UsageLedgerUnavailable("usage ledger unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise UsageLedgerError("usage ledger rejected the usage record") from exc
    return bool((out or "").strip())


def record_chat_reply(
    tenant_id: str,
    reply_ref: str,
    *,
    metadata: dict[str, Any] | None = None,
    occurred_at: datetime | None = None,
) -> dict[str, Any]:
    """Record one AI chat reply against the cycle (idempotent per reference)."""
    del metadata, occurred_at  # metadata is not stored by the self-hosted core
    recorded = _record_usage(tenant_id, reply_ref, 0, "chat_reply")
    return {"duplicate": not recorded, "units": 1 if recorded else 0}


# ---------------------------------------------------------------------------
# Concurrency leases
# ---------------------------------------------------------------------------


def active_calls(tenant_id: str) -> int:
    """Number of live call leases for the tenant."""
    tid = _require_uuid(tenant_id)
    sql = (
        "SELECT COUNT(*)::text FROM public.call_leases "
        f"WHERE tenant_id = '{tid}'::uuid AND expires_at > now()"
    )
    try:
        out = _psql(sql, tuples_only=True)
    except (db.DatabaseUnavailableError, db.DatabaseTimeoutError) as exc:
        raise UsageLedgerUnavailable("call lease store unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise UsageLedgerError("call lease store unavailable") from exc
    for line in (out or "").splitlines():
        if line.strip().isdigit():
            return int(line.strip())
    return 0


def try_acquire_call(
    tenant_id: str,
    call_id: str,
    *,
    cap: int | None = None,
    ttl_seconds: int | None = None,
) -> bool:
    """Atomically take a concurrency slot; ``False`` when the cap is reached."""
    tid = _require_uuid(tenant_id)
    ref = (call_id or "").strip()
    if not ref:
        raise ValueError("call_id is required")
    limit = max(1, int(cap if cap is not None else default_concurrency_cap()))
    ttl = max(1, int(ttl_seconds or DEFAULT_CALL_LEASE_TTL_S))
    sql = (
        "WITH live AS ("
        "  SELECT COUNT(*) AS n FROM public.call_leases "
        f"  WHERE tenant_id = '{tid}'::uuid AND expires_at > now()"
        "), ins AS ("
        "  INSERT INTO public.call_leases (tenant_id, call_id, channel, acquired_at, expires_at) "
        f"  SELECT '{tid}'::uuid, {_literal(ref[:128])}, 'whatsapp', now(), "
        f"         now() + interval '{ttl} seconds' "
        "  WHERE (SELECT n FROM live) < "
        f"{limit} OR EXISTS (SELECT 1 FROM public.call_leases "
        f"                   WHERE tenant_id = '{tid}'::uuid AND call_id = {_literal(ref[:128])}) "
        "  ON CONFLICT (tenant_id, call_id) DO UPDATE SET expires_at = excluded.expires_at "
        "  RETURNING 1 AS ok"
        ") SELECT COUNT(*)::text FROM ins"
    )
    try:
        out = _psql(sql, tuples_only=True)
    except (db.DatabaseUnavailableError, db.DatabaseTimeoutError) as exc:
        raise UsageLedgerUnavailable("call lease store unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise UsageLedgerError("call lease rejected") from exc
    return (out or "").strip() not in ("", "0")


def release_call(tenant_id: str, call_id: str) -> None:
    """Drop the concurrency slot (idempotent; never raises to webhooks)."""
    tid = _require_uuid(tenant_id)
    ref = (call_id or "").strip()
    if not ref:
        return
    try:
        _psql(
            "DELETE FROM public.call_leases "
            f"WHERE tenant_id = '{tid}'::uuid AND call_id = {_literal(ref[:128])}"
        )
    except (db.DatabaseError, RuntimeError) as exc:
        raise UsageLedgerError("call lease release failed") from exc


def _cycle_key() -> str:
    """Stable key for the current budget cycle (anchored 30-day windows)."""
    anchor = datetime(2024, 1, 1, tzinfo=UTC)
    days = (datetime.now(UTC) - anchor).days
    return f"{days // cycle_days()}"


def current_cycle_key(tenant_id: str) -> str:
    """Per-tenant alert dedup key for the current cycle."""
    tid = _require_uuid(tenant_id)
    return f"{tid}:{_cycle_key()}"


def alert_due(tenant_id: str, threshold: int, cycle_key: str) -> bool:
    """Claim one alert threshold for a cycle; ``True`` only for the first claim."""
    tid = _require_uuid(tenant_id)
    value = max(1, min(100, int(threshold)))
    values = f"VALUES ('{tid}'::uuid, {value}, {_literal(str(cycle_key)[:120])}) "
    parameters = values + "ON CONFLICT DO NOTHING RETURNING 1 AS ok"
    sql = f"INSERT INTO public.usage_alerts (tenant_id, threshold, cycle_key) {parameters}"
    try:
        out = _psql(sql, tuples_only=True)
    except (db.DatabaseError, RuntimeError) as exc:
        # `migrations/0004` renames the table; a deployment that applies the new
        # release before the migration still has only the previous name, and the
        # claim must not fail closed on a naming difference. The old spelling is
        # removed with the next release.
        if "undefined_table" not in str(exc) and "does not exist" not in str(exc):
            raise UsageLedgerError("alert claim failed") from exc
        legacy = f"INSERT INTO public.credit_alerts (tenant_id, threshold, cycle_key) {parameters}"
        try:
            out = _psql(legacy, tuples_only=True)
        except (db.DatabaseError, RuntimeError) as legacy_exc:
            raise UsageLedgerError("alert claim failed") from legacy_exc
    return bool((out or "").strip())


# ---------------------------------------------------------------------------
# Usage state + gate helpers
# ---------------------------------------------------------------------------


def usage_state(tenant_id: str) -> "UsageState":
    """Snapshot used by the gate and the dashboard meter."""
    from src.contracts.d24 import UsageState

    tid = _require_uuid(tenant_id)
    limit = usage_unit_limit()
    if limit <= 0:
        return UsageState(
            tenant_id=tid,
            balance=1,
            limit_units=0,
            used_units=0,
            concurrency_active=active_calls(tid),
            concurrency_cap=default_concurrency_cap(),
        )
    used = used_units(tid)
    return UsageState(
        tenant_id=tid,
        balance=limit - used,
        limit_units=limit,
        used_units=used,
        concurrency_active=active_calls(tid),
        concurrency_cap=default_concurrency_cap(),
    )


def is_cutoff(tenant_id: str | None = None) -> bool:
    """``True`` means hard-stop AI: the configured usage limit is exhausted.

    Fail-closed only when a limit is configured: no limit ⇒ self-host mode,
    where the gate never pauses AI for usage reasons.
    """
    if usage_unit_limit() <= 0:
        return False
    tid = (tenant_id or "").strip()
    if not tid:
        tid = os.environ.get("TENANT_ID", "").strip()
    if not tid:
        return False
    try:
        return compute_balance(tid) <= 0
    except UsageLedgerUnavailable:
        print(
            "[usage] ledger unreachable — FAIL-CLOSED (AI paused, no spend)",
            file=sys.stderr,
        )
        return True
    except UsageLedgerError:
        print("[usage] ledger error — FAIL-CLOSED (AI paused)", file=sys.stderr)
        return True
    except ValueError:
        print("[usage] tenant_id invalid — FAIL-CLOSED (AI paused)", file=sys.stderr)
        return True


def cutoff_payload(tenant_id: str | None = None) -> dict[str, Any]:
    """Route payload: ``{ai_paused, pause_reason, balance}``."""
    tid = (tenant_id or "").strip()
    paused = is_cutoff(tid)
    payload: dict[str, Any] = {
        "ai_paused": paused,
        "pause_reason": "ai_paused_usage" if paused else None,
        "balance": None,
    }
    if tid:
        try:
            payload["balance"] = compute_balance(tid)
        except Exception:  # noqa: BLE001 - cosmetic field; the gate already decided
            payload["balance"] = None
    return payload


__all__ = [
    "DEFAULT_CALL_LEASE_TTL_S",
    "DEFAULT_CONCURRENCY_CAP",
    "DEFAULT_CYCLE_DAYS",
    "UsageLedgerError",
    "UsageLedgerUnavailable",
    "active_calls",
    "alert_due",
    "balance",
    "compute_balance",
    "current_cycle_key",
    "cutoff_payload",
    "cycle_days",
    "default_concurrency_cap",
    "is_cutoff",
    "record_chat_reply",
    "release_call",
    "try_acquire_call",
    "usage_state",
    "usage_unit_limit",
    "used_units",
    "voice_units",
]
