"""Engine data contracts: the transport protocol, dry-run transport, context and results.

Imported by ``src.automation.engine``; see the package docstring of
``src.automation.parts.engine``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


class Transport(Protocol):
    """Efek yang boleh dipanggil mesin. Implementasi nyata ada di container."""

    def send_whatsapp(self, recipient: str, text: str) -> dict[str, Any]: ...
    def notify_team(self, text: str) -> dict[str, Any]: ...
    def webhook(self, url: str, payload: dict[str, Any]) -> dict[str, Any]: ...
    def update_request(self, request_id: str, status: str) -> dict[str, Any]: ...


@dataclass
class DryRunTransport:
    """Transport uji: mencatat niat, tidak pernah menghubungi apa pun."""

    calls: list[dict[str, Any]] = field(default_factory=list)

    def send_whatsapp(self, recipient: str, text: str) -> dict[str, Any]:
        self.calls.append({"channel": "whatsapp", "to": recipient, "text": text})
        return {"status": "dry_run"}

    def notify_team(self, text: str) -> dict[str, Any]:
        self.calls.append({"channel": "team", "to": "", "text": text})
        return {"status": "dry_run"}

    def webhook(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"channel": "webhook", "to": url, "text": ""})
        return {"status": "dry_run"}

    def update_request(self, request_id: str, status: str) -> dict[str, Any]:
        self.calls.append({"channel": "request", "to": request_id, "text": status})
        return {"status": "dry_run"}


@dataclass
class Context:
    """Data kejadian yang memicu otomasi, sudah berisi variabel template."""

    variables: dict[str, Any] = field(default_factory=dict)
    request_id: str = ""
    recipient: str = ""
    recipient_verified: bool = True
    opted_out: bool = False
    tenant_enabled: bool = True
    agent_paused: bool = False
    automation_active: bool = True
    sent_to_tenant_today: int = 0
    sent_to_customer_24h: int = 0
    request_when: datetime | None = None
    hours_open: bool | None = None


@dataclass
class StepResult:
    id: str
    type: str
    status: str  # done | waiting | skipped | failed
    detail: str = ""
    text: str = ""
    reason: str = ""
    defer_until: str = ""

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "type": self.type, "status": self.status}
        for key in ("detail", "text", "reason", "defer_until"):
            value = getattr(self, key)
            if value:
                out[key] = value
        return out


@dataclass
class RunResult:
    status: str  # done | waiting | failed | skipped
    steps: list[StepResult] = field(default_factory=list)
    skipped_reason: str = ""
    resume: dict[str, Any] | None = None
    variables: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status in ("done", "waiting")

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "status": self.status,
            "steps": [s.as_dict() for s in self.steps],
            "variables": self.variables,
        }
        if self.skipped_reason:
            out["skipped_reason"] = self.skipped_reason
        if self.resume:
            out["resume"] = self.resume
        return out

    def sent_customer_messages(self) -> int:
        return sum(
            1 for s in self.steps if s.type in ("message", "ask") and s.status == "done"
        )



def _continuation(steps, step_id):
    """Locate a saved cursor within its original lane, retaining all enclosing tails."""
    for index, step in enumerate(steps):
        if str(step.get('id') or '') == step_id:
            return step, steps[index + 1:]
        for lane in ('yes', 'no'):
            located = _continuation(step.get(lane) or [], step_id)
            if located:
                found, tail = located
                return found, tail + steps[index + 1:]
    return None
