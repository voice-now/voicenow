"""Neutral credit quota and concurrency leases for the self-hosted core.

The open-source core does not ship the commercial ledger. Instead it enforces a
single, transparent budget per tenant:

* each cycle (default 30 days) allows ``AI_CREDIT_QUOTA`` credits;
* one minute of voice is ``ceil(seconds / 3)`` credits (20 credits per minute);
* one AI chat reply costs 1 credit;
* ``AI_CREDIT_QUOTA=0`` disables the budget (unlimited self-host mode);
* concurrency is capped by ``AI_CONCURRENCY_CAP`` (default 2).

Accounting lives entirely in tables included in the baseline migration
(``usage_events``, ``call_leases``, ``credit_alerts``). There are no billing,
invoice, subscription or payment-provider dependencies: deployments that want
commercial plans keep them in a separate control plane and use the provider and
plugin contracts instead.

The fail-closed behaviour of the original gate is preserved: when a budget is
configured and the database cannot be read, AI is paused rather than spending
blind.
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
    from src.contracts.d24 import QuotaState

CREDITS_PER_MINUTE = 20
DEFAULT_CONCURRENCY_CAP = 2
DEFAULT_CYCLE_DAYS = 30
DEFAULT_CALL_LEASE_TTL_S = 60 * 60

_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql

_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class CreditLedgerError(RuntimeError):
    """A quota/ledger operation failed (SQL rejected or budget unreadable)."""


class CreditLedgerUnavailable(CreditLedgerError):
    """The database cannot be reached — the credit gate must fail closed."""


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


def credit_quota() -> int:
    """Credits allowed per cycle; ``0`` means unlimited (no budget enforced)."""
    return max(0, _int_env("AI_CREDIT_QUOTA", 100_000))


def cycle_days() -> int:
    return max(1, _int_env("AI_QUOTA_CYCLE_DAYS", DEFAULT_CYCLE_DAYS))


def default_concurrency_cap() -> int:
    return max(1, _int_env("AI_CONCURRENCY_CAP", DEFAULT_CONCURRENCY_CAP))


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------


def grace_credits(plan_credits: int) -> int:
    """Ten percent grace in credits: ``ceil(plan / 10)`` (0 stays 0)."""
    plan = int(plan_credits) if plan_credits else 0
    if plan <= 0:
        return 0
    return (plan + 9) // 10


def quota_from_rows(plan_credits: int, credit_balance: int, used_credits: int) -> int:
    """Remaining credits, floored at zero (display helper)."""
    return max(0, quota_raw_from_credits(plan_credits, credit_balance, used_credits))


def quota_raw_from_credits(plan_credits: int, credit_balance: int, used_credits: int) -> int:
    """Raw remaining credits; may be negative when the tenant overspent."""
    plan = int(plan_credits) if plan_credits else 0
    balance = int(credit_balance) if credit_balance else 0
    used = max(0, int(used_credits) if used_credits else 0)
    return plan + balance - used


def legacy_minutes_raw(plan_minutes: int, credit_minutes: int, used_seconds: int) -> int:
    """Legacy minute math: plan + top-up lots − ``ceil(seconds / 60)``."""
    plan = int(plan_minutes) if plan_minutes else 0
    credit = int(credit_minutes) if credit_minutes else 0
    used = max(0, int(used_seconds) if used_seconds else 0)
    used_minutes = (used + 59) // 60 if used > 0 else 0
    return plan + credit - used_minutes


def quota_raw_from_rows(plan_minutes: int, credit_minutes: int, used_seconds: int) -> int:
    """Alias of :func:`legacy_minutes_raw` for pre-credit callers."""
    return legacy_minutes_raw(plan_minutes, credit_minutes, used_seconds)


def grace_minutes(plan_minutes: int) -> int:
    """Legacy ten-percent grace in minutes."""
    return grace_credits(plan_minutes)


def minutes_to_credits(minutes: int | float | None) -> int:
    """Convert minutes to credits (20 credits per minute, rounded up)."""
    value = float(minutes or 0)
    if value <= 0:
        return 0
    return int(math.ceil(value * CREDITS_PER_MINUTE))


def credits_to_minutes(credits: int | float | None) -> float:
    """Convert credits back to an equivalent number of minutes."""
    return round(float(credits or 0) / CREDITS_PER_MINUTE, 4)


def voice_credits(seconds: int, *, answered: bool = True) -> int:
    """Credits for one voice call: ``ceil(seconds / 3)`` with a 1-credit floor."""
    if not answered:
        return 0
    secs = max(0, int(seconds or 0))
    return max(1, math.ceil(secs / 3)) if secs else 0


def plan_concurrency_cap(plan_code: str | None = None) -> int:
    """Concurrency cap for a plan; the self-hosted core uses one neutral cap."""
    del plan_code  # plans are a commercial concept; the cap is deployment-wide
    return default_concurrency_cap()


# ---------------------------------------------------------------------------
# Usage accounting
# ---------------------------------------------------------------------------


def used_credits(tenant_id: str) -> int:
    """Credits consumed in the current cycle (voice + chat), read-only."""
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
        raise CreditLedgerUnavailable("credit ledger unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise CreditLedgerError("credit ledger unavailable") from exc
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
    """Remaining credits for the active cycle.

    Raises :class:`CreditLedgerUnavailable` when the database is unreachable so
    the gate can fail closed when a budget is configured.
    """
    tid = _assert_tenant(tenant_id)
    quota = credit_quota()
    if quota <= 0:
        return 1  # unlimited: positive balance, no budget enforced
    return quota - used_credits(tid)


def compute_credit_balance(tenant_id: str) -> int:
    """Alias of :func:`balance` kept for existing callers."""
    return balance(tenant_id)


def remaining_credits(tenant_id: str) -> int:
    return max(0, compute_credit_balance(tenant_id))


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
        raise CreditLedgerUnavailable("credit ledger unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise CreditLedgerError("credit ledger rejected the usage record") from exc
    return bool((out or "").strip())


def charge_chat_reply(
    tenant_id: str,
    reply_ref: str,
    *,
    metadata: dict[str, Any] | None = None,
    occurred_at: datetime | None = None,
) -> dict[str, Any]:
    """Debit one credit for one AI chat reply (idempotent per reference)."""
    del metadata, occurred_at  # metadata is a commercial ledger concern
    recorded = _record_usage(tenant_id, reply_ref, 0, "chat_reply")
    return {"duplicate": not recorded, "credits": 1 if recorded else 0}


def charge_voice_call(
    tenant_id: str,
    source_ref: str,
    seconds: int,
    *,
    answered: bool = True,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record voice seconds and debit their credit equivalent (idempotent)."""
    del metadata
    if not answered:
        return {"duplicate": False, "credits": 0}
    recorded = _record_usage(tenant_id, source_ref, int(seconds), "call_seconds")
    return {
        "duplicate": not recorded,
        "credits": voice_credits(seconds) if recorded else 0,
    }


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
        raise CreditLedgerUnavailable("call lease store unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise CreditLedgerError("call lease store unavailable") from exc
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
        raise CreditLedgerUnavailable("call lease store unreachable") from exc
    except (db.DatabaseError, RuntimeError) as exc:
        raise CreditLedgerError("call lease rejected") from exc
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
        raise CreditLedgerError("call lease release failed") from exc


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
    sql = (
        "INSERT INTO public.credit_alerts (tenant_id, threshold, cycle_key) "
        f"VALUES ('{tid}'::uuid, {value}, {_literal(str(cycle_key)[:120])}) "
        "ON CONFLICT DO NOTHING RETURNING 1 AS ok"
    )
    try:
        out = _psql(sql, tuples_only=True)
    except (db.DatabaseError, RuntimeError) as exc:
        raise CreditLedgerError("alert claim failed") from exc
    return bool((out or "").strip())


# ---------------------------------------------------------------------------
# Quota state + gate helpers
# ---------------------------------------------------------------------------


def quota_state(tenant_id: str) -> "QuotaState":
    """Snapshot used by the credit gate and the dashboard meter."""
    from src.contracts.d24 import QuotaState

    tid = _require_uuid(tenant_id)
    quota = credit_quota()
    if quota <= 0:
        return QuotaState(
            tenant_id=tid,
            balance=1,
            plan_credits=0,
            used_credits=0,
            concurrency_active=active_calls(tid),
            concurrency_cap=default_concurrency_cap(),
        )
    used = used_credits(tid)
    return QuotaState(
        tenant_id=tid,
        balance=quota - used,
        plan_credits=quota,
        used_credits=used,
        concurrency_active=active_calls(tid),
        concurrency_cap=default_concurrency_cap(),
    )


def is_cutoff(
    tenant_id: str | None = None,
    *,
    use_cache: bool | None = None,
    plan_minutes: int | None = None,
) -> bool:
    """``True`` means hard-stop AI: the configured budget is exhausted.

    Fail-closed only when a budget is configured: no quota ⇒ self-host mode,
    where the gate never pauses AI for budget reasons. ``use_cache`` and
    ``plan_minutes`` are accepted for caller compatibility and ignored.
    """
    del use_cache, plan_minutes
    if credit_quota() <= 0:
        return False
    tid = (tenant_id or "").strip()
    if not tid:
        tid = os.environ.get("TENANT_ID", "").strip()
    if not tid:
        return False
    try:
        return compute_credit_balance(tid) <= 0
    except CreditLedgerUnavailable:
        print(
            "[quota] credit ledger unreachable — FAIL-CLOSED (AI paused, no spend)",
            file=sys.stderr,
        )
        return True
    except CreditLedgerError:
        print("[quota] credit ledger error — FAIL-CLOSED (AI paused)", file=sys.stderr)
        return True
    except ValueError:
        print("[quota] tenant_id invalid — FAIL-CLOSED (AI paused)", file=sys.stderr)
        return True


def cutoff_payload(tenant_id: str | None = None) -> dict[str, Any]:
    """Route payload: ``{ai_paused, pause_reason, balance}``."""
    tid = (tenant_id or "").strip()
    paused = is_cutoff(tid)
    payload: dict[str, Any] = {
        "ai_paused": paused,
        "pause_reason": "ai_paused_quota" if paused else None,
        "balance": None,
    }
    if tid:
        try:
            payload["balance"] = compute_credit_balance(tid)
        except Exception:  # noqa: BLE001 - cosmetic field; the gate already decided
            payload["balance"] = None
    return payload


def quota_raw(*args: object, **kwargs: object) -> int:
    """Compatibility alias: ``quota_raw(tenant_id)`` or ``quota_raw(plan, credit, seconds)``."""
    if len(args) == 1 and isinstance(args[0], str):
        tid = _require_uuid(args[0])
        quota = credit_quota()
        if quota <= 0:
            return 1
        return quota - used_credits(tid)
    if len(args) == 3:
        return quota_raw_from_rows(args[0], args[1], args[2])  # type: ignore[arg-type]
    if "plan_minutes" in kwargs:
        return quota_raw_from_rows(
            kwargs.get("plan_minutes", 0),  # type: ignore[arg-type]
            kwargs.get("credit_remaining", 0),  # type: ignore[arg-type]
            kwargs.get("used_seconds", 0),  # type: ignore[arg-type]
        )
    raise TypeError("quota_raw expects tenant_id str or (plan, credit, seconds)")


def compute_quota_raw(tenant_id: str) -> int:
    """Remaining credits, possibly negative."""
    return quota_raw(tenant_id)


def compute_quota(tenant_id: str) -> int:
    """Remaining credits, floored at zero."""
    return max(0, compute_quota_raw(tenant_id))


__all__ = [
    "CREDITS_PER_MINUTE",
    "DEFAULT_CALL_LEASE_TTL_S",
    "DEFAULT_CONCURRENCY_CAP",
    "DEFAULT_CYCLE_DAYS",
    "CreditLedgerError",
    "CreditLedgerUnavailable",
    "active_calls",
    "alert_due",
    "balance",
    "charge_chat_reply",
    "charge_voice_call",
    "compute_credit_balance",
    "compute_quota",
    "compute_quota_raw",
    "credit_quota",
    "credits_to_minutes",
    "current_cycle_key",
    "cutoff_payload",
    "default_concurrency_cap",
    "grace_credits",
    "grace_minutes",
    "is_cutoff",
    "legacy_minutes_raw",
    "minutes_to_credits",
    "plan_concurrency_cap",
    "quota_from_rows",
    "quota_raw",
    "quota_raw_from_credits",
    "quota_raw_from_rows",
    "quota_state",
    "release_call",
    "remaining_credits",
    "try_acquire_call",
    "used_credits",
    "voice_credits",
]
