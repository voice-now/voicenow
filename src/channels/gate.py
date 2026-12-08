"""Usage gate + concurrency cap — the guardrail that runs before any AI call.

Enforced rules (fail-closed):

* Remaining usage ``<= 0`` -> AI stops; the message still lands in the Human
  Inbox (``human_inbox_fallback=True``) and no provider cost occurs.
* Concurrency slots per tenant (``AI_CONCURRENCY_CAP``) are taken through
  ``call_leases``; a full pool -> ``concurrency_cap``.
* Unreachable usage store -> ``ledger_unavailable``; **AI does not run**.
* Thresholds at 80% and 100% are de-duplicated per cycle; operator pressure is
  reported when live calls reach >= 70% of the configured capacity.

This module keeps no state of its own: every decision comes from
:mod:`src.control_plane.usage_limits` and operator environment variables.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Literal

from src.control_plane import usage_limits as ledger
from src.contracts.d24 import CHANNEL_CAPABILITIES, ChannelKind, UsageState

log = logging.getLogger(__name__)

# ``ai_paused_usage_limit`` is the wire value persisted as ``handoff_reason``.
# Rows written by the previous release carry the older commercial spelling;
# migration 0004 rewrites them and
# :func:`src.contracts.d24.normalize_handoff_reason` accepts both while a
# deployment is mid-upgrade.
GateReason = Literal[
    "ok",
    "ai_paused_usage_limit",
    "concurrency_cap",
    "ledger_unavailable",
    "channel_inactive",
]

DEFAULT_MAX_CONCURRENT = 40
GLOBAL_PRESSURE_PCT = 70
ALERT_THRESHOLDS: tuple[int, ...] = (80, 100)


@dataclass(frozen=True, slots=True)
class GateDecision:
    """Pre-flight result for one inbound event (call or message)."""

    allow: bool
    reason: GateReason
    usage: UsageState | None = None
    human_inbox_fallback: bool = False
    lease_acquired: bool = False
    alerts: tuple[int, ...] = ()
    detail: str = ""
    channel: ChannelKind = "whatsapp"

    @property
    def ai_paused(self) -> bool:
        return self.reason == "ai_paused_usage_limit"

    def to_payload(self) -> dict[str, Any]:
        return {
            "allow": self.allow,
            "reason": self.reason,
            "human_inbox_fallback": self.human_inbox_fallback,
            "lease_acquired": self.lease_acquired,
            "alerts": list(self.alerts),
            "detail": self.detail,
            "channel": self.channel,
            "usage": self.usage.to_payload() if self.usage else None,
        }


def channel_active(channel: str) -> bool:
    """Only channels with ``active=True`` in the catalogue may invoke the AI."""
    capability = CHANNEL_CAPABILITIES.get(str(channel))  # type: ignore[arg-type]
    return bool(capability and capability.active)


def _alerts_due(tenant_id: str, state: UsageState) -> tuple[int, ...]:
    """Klaim alert 80/100% per siklus, lalu kirim email owner (tidak pernah raise)."""
    due = state.alerts_due(ALERT_THRESHOLDS)
    if not due:
        return ()
    try:
        cycle_key = ledger.current_cycle_key(tenant_id)
    except Exception:  # noqa: BLE001 — siklus tak dikenal tidak boleh memblokir AI
        cycle_key = "unknown"
    claimed: list[int] = []
    for threshold in due:
        try:
            if not ledger.alert_due(tenant_id, threshold, cycle_key):
                continue
        except Exception:  # noqa: BLE001 — dedup gagal: jangan menahan AI
            continue
        claimed.append(threshold)
        _notify_owner(tenant_id, state, threshold)
    return tuple(claimed)


def _notify_owner(tenant_id: str, state: UsageState, threshold: int) -> None:
    """Log the owner alert; mail transport is a deployment concern, not a gate."""
    subject = (
        "Your AI usage is almost at the configured limit"
        if threshold < 100
        else "Your AI usage limit is reached - AI paused"
    )
    text = (
        f"AI usage reached {state.used_percent}% of the "
        f"{state.limit_units}-unit allowance. "
        f"{max(0, state.balance)} units left."
    )
    if threshold >= 100:
        text += (
            "\n\nAI is paused and new messages go to the Human Inbox until the "
            "usage limit is raised."
        )
    log.warning("owner usage alert (tenant=%s threshold=%s): %s %s", tenant_id, threshold, subject, text)


def preflight(
    tenant_id: str,
    call_id: str,
    *,
    channel: ChannelKind = "whatsapp",
    reserve_call: bool = True,
    ttl_seconds: int | None = None,
) -> GateDecision:
    """Pre-flight decision: run the AI, or stop with a reason.

    ``reserve_call=False`` is used for chat messages (no call slot) so the usage
    gate still applies without consuming call concurrency.
    """
    if not channel_active(channel):
        return GateDecision(
            allow=False,
            reason="channel_inactive",
            channel=channel,
            detail=f"channel {channel} is not active yet",
        )
    try:
        state = ledger.usage_state(tenant_id)
    except ledger.UsageLedgerUnavailable:
        return GateDecision(
            allow=False,
            reason="ledger_unavailable",
            channel=channel,
            human_inbox_fallback=True,
            detail="usage ledger unreachable: AI does not run (fail-closed)",
        )
    except ledger.UsageLedgerError:
        return GateDecision(
            allow=False,
            reason="ledger_unavailable",
            channel=channel,
            human_inbox_fallback=True,
            detail="usage ledger rejected the request: AI does not run (fail-closed)",
        )

    alerts = _alerts_due(tenant_id, state)

    if state.ai_paused:
        return GateDecision(
            allow=False,
            reason="ai_paused_usage_limit",
            usage=state,
            channel=channel,
            human_inbox_fallback=True,
            alerts=alerts,
            detail=(
                f"remaining usage {state.balance} <= 0: messages go to the Human Inbox, "
                "AI does not run (no provider cost)"
            ),
        )

    if not reserve_call:
        return GateDecision(
            allow=True, reason="ok", usage=state, channel=channel, alerts=alerts
        )

    kwargs: dict[str, Any] = {"cap": state.concurrency_cap}
    if ttl_seconds is not None:
        kwargs["ttl_seconds"] = ttl_seconds
    try:
        acquired = ledger.try_acquire_call(tenant_id, call_id, **kwargs)
    except ledger.UsageLedgerUnavailable:
        return GateDecision(
            allow=False,
            reason="ledger_unavailable",
            usage=state,
            channel=channel,
            human_inbox_fallback=True,
            alerts=alerts,
            detail="concurrency lease could not be recorded: AI does not run (fail-closed)",
        )
    except ledger.UsageLedgerError:
        return GateDecision(
            allow=False,
            reason="ledger_unavailable",
            usage=state,
            channel=channel,
            human_inbox_fallback=True,
            alerts=alerts,
            detail="concurrency lease rejected by the usage ledger: AI does not run (fail-closed)",
        )

    if not acquired:
        return GateDecision(
            allow=False,
            reason="concurrency_cap",
            usage=state,
            channel=channel,
            alerts=alerts,
            detail=(
                "concurrent call cap reached "
                f"({state.concurrency_active}/{state.concurrency_cap})"
            ),
        )
    return GateDecision(
        allow=True,
        reason="ok",
        usage=state,
        channel=channel,
        lease_acquired=True,
        alerts=alerts,
    )


def release_call(tenant_id: str, call_id: str) -> None:
    """Release the concurrency slot (idempotent; never raises to webhooks)."""
    try:
        ledger.release_call(tenant_id, call_id)
    except Exception:  # noqa: BLE001 — pelepasan slot tidak boleh memutus panggilan
        log.warning("call lease release failed")


def active_calls(tenant_id: str) -> int:
    """Number of live tenant calls (0 when the ledger is unreadable)."""
    try:
        return ledger.active_calls(tenant_id)
    except Exception:  # noqa: BLE001
        return 0


def _max_concurrent() -> int:
    raw = os.environ.get("AI_MAX_CONCURRENT_CALLS", "").strip()
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_MAX_CONCURRENT
    return value if value > 0 else DEFAULT_MAX_CONCURRENT


def global_concurrency_pressure(*, live_calls: int | None = None) -> dict[str, Any]:
    """Global concurrency pressure: report operator pressure at >= 70%.

    ``live_calls`` may be injected (unit tests / cached metric); by default it is
    counted from live ``call_leases``. An unreadable ledger returns
    ``available=False`` and ``pressure=False`` (never a false health claim).
    """
    maximum = _max_concurrent()
    if live_calls is None:
        try:
            from src.control_plane import db

            raw = db.psql(
                "SELECT count(*) FROM public.call_leases WHERE expires_at > now()",
                tuples_only=True,
            )
            live_calls = int((raw or "0").strip() or 0)
        except Exception:  # noqa: BLE001
            return {
                "available": False,
                "live_calls": None,
                "max_concurrent": maximum,
                "ratio": 0.0,
                "threshold_pct": GLOBAL_PRESSURE_PCT,
                "pressure": False,
                "alert": False,
                "reason": "call_leases_unavailable",
            }
    live = max(0, int(live_calls))
    ratio = round(live / maximum, 4) if maximum else 0.0
    pressure = bool(maximum) and (live / maximum) * 100 >= GLOBAL_PRESSURE_PCT
    return {
        "available": True,
        "live_calls": live,
        "max_concurrent": maximum,
        "ratio": ratio,
        "threshold_pct": GLOBAL_PRESSURE_PCT,
        "pressure": pressure,
        "alert": pressure,
        "reason": "operator_pressure" if pressure else "ok",
    }


def operator_pressure_alert() -> dict[str, Any]:
    """Report global pressure when live calls cross the operator threshold.

    The open-source core has no mail transport: the alert is logged and the
    dict result is returned for a cron/health caller to consume.
    """
    pressure = global_concurrency_pressure()
    if not pressure.get("available") or not pressure.get("alert"):
        return pressure
    log.warning(
        "global call capacity pressure: %s/%s live calls (>= %s%%)",
        pressure["live_calls"],
        pressure["max_concurrent"],
        GLOBAL_PRESSURE_PCT,
    )
    return pressure


__all__ = [
    "ALERT_THRESHOLDS",
    "DEFAULT_MAX_CONCURRENT",
    "GLOBAL_PRESSURE_PCT",
    "GateDecision",
    "GateReason",
    "active_calls",
    "channel_active",
    "global_concurrency_pressure",
    "operator_pressure_alert",
    "preflight",
    "release_call",
]
