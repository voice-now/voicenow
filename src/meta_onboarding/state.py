"""Position in the one-paste WhatsApp wizard: stages, transitions, storage.

The wizard is a straight line with two detours stored as flags, not stages:

``idle → secrets_saved → token_verified → waba_resolved → app_linked →
webhook_registered → number_ready → inbound_proven``

``skipped_whatsapp`` (D2, "Later" after ``/start``) and ``skipped_public_url``
(D5, "Skip for now" on the public-URL step) live in ``payload["skips"]`` so a
person who skipped is never forced back to that step, and progress is kept.

Every transition is safe to repeat. A stage only moves forward, one step at a
time; a re-run of the same step reports the stored truth instead of writing a
second row. ``reset`` returns to ``idle`` and keeps the token and the audit
trail (``meta_onboarding_events``).

Nothing secret belongs in this module: the payload holds ids, the discovery
path, the shared verify token and timestamps only.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from src.control_plane import db

STAGES: tuple[str, ...] = (
    "idle",
    "secrets_saved",
    "token_verified",
    "waba_resolved",
    "app_linked",
    "webhook_registered",
    "number_ready",
    "inbound_proven",
)
RANK: dict[str, int] = {stage: index for index, stage in enumerate(STAGES)}
TERMINAL = "inbound_proven"

# What the stage before a step must be. `inbound_proven` additionally needs
# `webhook_registered`, which is always true once `number_ready` is reached;
# it is listed explicitly so the rule reads as written in the spec.
PREDECESSORS: dict[str, frozenset[str]] = {
    "secrets_saved": frozenset({"idle"}),
    "token_verified": frozenset({"secrets_saved"}),
    "waba_resolved": frozenset({"token_verified"}),
    "app_linked": frozenset({"waba_resolved"}),
    "webhook_registered": frozenset({"app_linked"}),
    "number_ready": frozenset({"webhook_registered"}),
    "inbound_proven": frozenset({"number_ready", "webhook_registered"}),
}

SKIP_FLAGS = {
    "whatsapp": "skipped_whatsapp",
    "public_url": "skipped_public_url",
}

# Human-facing name of each step, used by the API "what is missing" list. The
# UI owns the words it shows; these are short identifiers for support and CLI.
STEP_LABELS: dict[str, str] = {
    "secrets_saved": "Save the app credentials",
    "token_verified": "Check the token",
    "waba_resolved": "Choose the WhatsApp Business Account",
    "app_linked": "Link the app to the account",
    "webhook_registered": "Register the webhook",
    "number_ready": "Register the number",
    "inbound_proven": "Prove a message arrives",
}


class StateError(RuntimeError):
    """A transition the machine refuses; the message is safe to show as is."""


class StateStoreUnavailable(RuntimeError):
    """The state store is unreachable. Callers map this to HTTP 503."""


@dataclass(frozen=True)
class OnboardingState:
    """One tenant's stored position, with the flags already unpacked."""

    tenant_id: str
    stage: str = "idle"
    payload: dict[str, Any] = field(default_factory=dict)
    skipped_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def skips(self) -> dict[str, str]:
        value = self.payload.get("skips")
        return dict(value) if isinstance(value, dict) else {}

    def skipped(self, scope: str) -> bool:
        return scope in self.skips

    def at_least(self, stage: str) -> bool:
        return RANK.get(self.stage, 0) >= RANK.get(stage, 0)

    @property
    def next_stage(self) -> str | None:
        index = RANK.get(self.stage, 0) + 1
        return STAGES[index] if index < len(STAGES) else None

    def missing(self) -> list[dict[str, str]]:
        """Every step still in front of the person, in order."""
        current = RANK.get(self.stage, 0)
        return [
            {"stage": stage, "label": STEP_LABELS.get(stage, stage)}
            for stage in STAGES[current + 1 :]
        ]

    def public(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "next_stage": self.next_stage,
            "missing": self.missing(),
            "skips": self.skips,
            "has_public_url": bool(self.payload.get("public_url_ok")),
            "updated_at": _iso(self.updated_at),
        }


# ---------------------------------------------------------------------------
# Pure transition rules
# ---------------------------------------------------------------------------


def can_advance(current: str, target: str) -> bool:
    """True when ``target`` may follow ``current`` without skipping a step."""
    if current not in RANK or target not in RANK:
        return False
    if RANK[target] != RANK[current] + 1:
        return False
    allowed = PREDECESSORS.get(target)
    return allowed is None or current in allowed


def next_stage(current: str) -> str | None:
    index = RANK.get(current, 0) + 1
    return STAGES[index] if index < len(STAGES) else None


def require_transition(current: str, target: str) -> None:
    if target not in RANK:
        raise StateError(f"unknown onboarding stage: {target}")
    if RANK[target] <= RANK.get(current, 0):
        # Re-running a finished step reports the current truth, never an error.
        return
    if not can_advance(current, target):
        raise StateError(
            f"cannot move from {current} to {target}: finish {next_stage(current)} first"
        )


def idempotency_key(*parts: Any) -> str:
    """Stable key for one remote write, so a retry cannot repeat it."""
    payload = json.dumps([str(part) for part in parts], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def mask_id(value: Any) -> str:
    """Show the last four characters of an id, never the whole value."""
    text = str(value or "").strip()
    if not text:
        return ""
    return "…" + text[-4:] if len(text) > 4 else "…" + text


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Store access (one tiny seam so tests never need a database)
# ---------------------------------------------------------------------------


def _query(sql: str) -> str:
    try:
        return db.psql_service(sql)
    except db.DatabaseError as exc:
        raise StateStoreUnavailable("onboarding store unavailable") from exc


def _tenant(value: str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise StateError("invalid tenant") from exc


def _row(text: str) -> dict[str, Any] | None:
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line == "null":
            continue
        value = json.loads(line)
        return value if isinstance(value, dict) else None
    return None


def _parse_ts(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def load(tenant_id: str) -> OnboardingState:
    """Read the stored position. A tenant with no row is at ``idle``."""
    tid = _tenant(tenant_id)
    row = _row(
        _query(
            "select coalesce(json_build_object('stage',stage,'payload',payload,"
            "'skipped_at',skipped_at,'updated_at',updated_at)::text,'null') "
            f"from public.meta_onboarding_state where tenant_id='{tid}'"
        )
    )
    if not row:
        return OnboardingState(tenant_id=tid)
    stage = str(row.get("stage") or "idle")
    payload = row.get("payload")
    return OnboardingState(
        tenant_id=tid,
        stage=stage if stage in RANK else "idle",
        payload=dict(payload) if isinstance(payload, dict) else {},
        skipped_at=_parse_ts(row.get("skipped_at")),
        updated_at=_parse_ts(row.get("updated_at")),
    )


def save(
    tenant_id: str,
    *,
    stage: str | None = None,
    payload: dict[str, Any] | None = None,
    skipped_at: datetime | None = None,
) -> OnboardingState:
    """Write the current truth, merging ``payload`` into the stored object.

    ``stage`` only ever moves forward; passing the current stage or an earlier
    one keeps the stored value, so a repeated step is a no-op rather than a
    second row. Use :func:`reset` to go back to ``idle`` on purpose.
    """
    tid = _tenant(tenant_id)
    if stage is not None and stage not in RANK:
        raise StateError(f"unknown onboarding stage: {stage}")
    payload_sql = "{}" if payload is None else _json_literal(payload)
    stage_sql = "null" if stage is None else db.sql_literal(stage)
    skipped_sql = "null" if skipped_at is None else f"timestamptz {db.sql_literal(skipped_at.isoformat())}"
    _query(
        f"""insert into public.meta_onboarding_state as s
            (tenant_id, stage, payload, skipped_at, updated_at)
            values ('{tid}', coalesce({stage_sql}, 'idle'), {payload_sql},
                    {skipped_sql}, now())
            on conflict (tenant_id) do update set
              stage = case
                when {stage_sql} is null then s.stage
                when array_position(array{_stage_array()}, {stage_sql})
                     > array_position(array{_stage_array()}, s.stage)
                then {stage_sql} else s.stage end,
              payload = s.payload || excluded.payload,
              skipped_at = coalesce({skipped_sql}, s.skipped_at),
              updated_at = now()"""
    )
    return load(tid)


def _stage_array() -> str:
    return "[" + ",".join(db.sql_literal(stage) for stage in STAGES) + "]"


def _json_literal(value: dict[str, Any]) -> str:
    return db.sql_literal(json.dumps(value, ensure_ascii=False, default=str)) + "::jsonb"


def advance(tenant_id: str, target: str, *, payload: dict[str, Any] | None = None) -> OnboardingState:
    """Move to ``target`` if the machine allows it, then store it."""
    current = load(tenant_id)
    require_transition(current.stage, target)
    if RANK.get(target, 0) <= RANK.get(current.stage, 0):
        # Re-run: report the stored truth, do not write a second transition.
        merged = dict(current.payload)
        merged.update(payload or {})
        if merged != current.payload:
            return save(tenant_id, payload=payload)
        return current
    saved = save(tenant_id, stage=target, payload=payload)
    record_event(saved.tenant_id, target, "advance")
    return saved


def skip(tenant_id: str, scope: str, *, payload: dict[str, Any] | None = None) -> OnboardingState:
    """Record a D2/D5 skip without changing the stage."""
    if scope not in SKIP_FLAGS:
        raise StateError(f"unknown skip: {scope}")
    current = load(tenant_id)
    now = datetime.now(timezone.utc)
    skips = dict(current.skips)
    skips[scope] = _iso(now) or ""
    merged = dict(payload or {})
    return save(
        tenant_id,
        payload={**merged, "skips": skips},
        skipped_at=now,
    )


def reset(tenant_id: str) -> OnboardingState:
    """Return to ``idle``. Keeps the token, the credentials and the audit trail."""
    tid = _tenant(tenant_id)
    _query(
        "update public.meta_onboarding_state "
        f"set stage='idle', payload=payload || '{{\"reset_at\":\"{_iso(datetime.now(timezone.utc))}\"}}'::jsonb, "
        f"updated_at=now() where tenant_id='{tid}'"
    )
    record_event(tid, "idle", "reset")
    return load(tid)


def record_event(tenant_id: str, stage: str, event: str) -> None:
    """Append one audit row. Best effort: a failure never blocks the wizard."""
    tid = _tenant(tenant_id)
    try:
        _query(
            "insert into public.meta_onboarding_events (tenant_id, stage, event) "
            f"values ('{tid}', {db.sql_literal(stage)}, {db.sql_literal(event)})"
        )
    except StateStoreUnavailable:
        return


__all__ = [
    "OnboardingState",
    "PREDECESSORS",
    "RANK",
    "SKIP_FLAGS",
    "STAGES",
    "STEP_LABELS",
    "StateError",
    "StateStoreUnavailable",
    "advance",
    "can_advance",
    "idempotency_key",
    "load",
    "mask_id",
    "next_stage",
    "record_event",
    "require_transition",
    "reset",
    "save",
    "skip",
]
