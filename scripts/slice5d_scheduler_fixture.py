#!/usr/bin/env python3
"""Scheduler fixture for slice 5d: due times and due-job ordering.

Run on two trees and compare byte for byte::

    python scripts/slice5d_scheduler_fixture.py --now 2026-03-01T02:00:00+00:00 \
        artifacts/slice5d_scheduler_base.json
    python scripts/slice5d_scheduler_fixture.py --now 2026-03-01T02:00:00+00:00 \
        artifacts/slice5d_scheduler_after.json
    cmp artifacts/slice5d_scheduler_base.json artifacts/slice5d_scheduler_after.json

Point it at another checkout with ``SLICE5D_ROOT``::

    SLICE5D_ROOT=/path/to/base python scripts/slice5d_scheduler_fixture.py \
        --now 2026-03-01T02:00:00+00:00 out.json

``--now`` is the frozen clock for the whole run: it is passed as ``now=`` to
every scheduler call and it replaces the scheduler's internal ``_now()`` while
the script runs, so even the inbound STOP/START trigger reference (which the
module derives from the wall clock) is fixed.

The fixture fixes a tenant snapshot (a set of automation rules), a frozen clock
and a fake transport, then records:

* every automation run per trigger and its ordered steps;
* every next-fire time the rules produced, sorted by instant, for the 24 hours
  after the clock (the 30-hour wait falls outside the window);
* the order ``resume_due`` processed an unsorted due queue in;
* the report payloads sent to the control plane.

The module has no cron expression parser (triggers are event names and waits are
durations), so "next fire" here means the ``resume`` due time the scheduler
computes for a wait or a quiet-hours defer: the scheduling surface this module
owns.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("SLICE5D_ROOT") or Path(__file__).resolve().parent.parent).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

for _name in (
    "AUTOMATION_ENABLED", "AUTOMATION_SCHEDULER", "AGENT_TZ",
    "AUTOMATION_QUIET_START", "AUTOMATION_QUIET_END",
    "AUTOMATION_DAILY_PER_TENANT", "AUTOMATION_DAILY_PER_CUSTOMER",
):
    os.environ.pop(_name, None)

from src.automation import runtime_config  # noqa: E402
from src.automation import scheduler  # noqa: E402
from src.automation.scheduler import (  # noqa: E402
    agent_called,
    call_ended,
    handle_inbound_stop,
    request_event,
    resume_due,
)

TENANT = "tenant-slice5d"
TZ_NAME = "Asia/Makassar"
TZ = ZoneInfo(TZ_NAME)
DEFAULT_NOW = datetime(2026, 3, 1, 2, 0, tzinfo=UTC)  # 10:00 WITA
QUIET_OFFSET = timedelta(hours=11, minutes=30)         # -> 21:30 WITA

#: The clock patched onto ``src.automation.scheduler._now`` for the whole run.
_CLOCK: dict[str, datetime] = {"now": DEFAULT_NOW}


def _frozen_now() -> datetime:
    return _CLOCK["now"]


scheduler._now = _frozen_now


class FakeTransport:
    """Records calls and answers with fixed WhatsApp outcomes."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def send_whatsapp(self, recipient: str, text: str) -> dict:
        self.calls.append({"channel": "whatsapp", "to": recipient, "text": text})
        return {"status": "sent", "message_id": f"wamid.{len(self.calls):04d}"}

    def notify_team(self, text: str) -> dict:
        self.calls.append({"channel": "team", "to": "", "text": text})
        return {"status": "sent"}

    def webhook(self, url: str, payload: dict) -> dict:
        self.calls.append({"channel": "webhook", "to": url, "text": ""})
        return {"status": "sent"}

    def update_request(self, request_id: str, status: str) -> dict:
        self.calls.append({"channel": "request", "to": request_id, "text": status})
        return {"status": "done"}


def rule(rule_id: str, trigger: dict, steps: list[dict]) -> dict:
    return {
        "id": rule_id,
        "version": {"name": rule_id, "trigger": trigger, "steps": steps},
    }


def wait(step_id: str, amount: float, unit: str = "menit") -> dict:
    return {"id": step_id, "type": "wait", "amount": amount, "unit": unit}


def message(step_id: str, text: str) -> dict:
    return {"id": step_id, "type": "message", "text": text}


RULES = [
    rule("auto-call", {"type": "call_ended"}, [message("m_call", "Terima kasih {nama}")]),
    rule("auto-request", {"type": "request_confirmed"},
         [message("m_conf", "Permintaan dikonfirmasi")]),
    rule("auto-now", {"type": "request_new"}, [message("m_now", "Segera: {nama}")]),
    rule("auto-10m", {"type": "request_new"},
         [wait("w_10m", 10), message("m_10m", "Sepuluh menit")]),
    rule("auto-90m", {"type": "request_new"},
         [wait("w_90m", 90), message("m_90m", "Sembilan puluh menit")]),
    rule("auto-3h", {"type": "request_new"},
         [wait("w_3h", 3, "jam"), message("m_3h", "Tiga jam")]),
    rule("auto-8h", {"type": "request_new"},
         [wait("w_8h", 8, "jam"), message("m_8h", "Delapan jam")]),
    rule("auto-20h", {"type": "request_new"},
         [wait("w_20h", 20, "jam"), message("m_20h", "Dua puluh jam")]),
    rule("auto-30h", {"type": "request_new"},
         [wait("w_30h", 30, "jam"), message("m_30h", "Tiga puluh jam")]),
    rule("auto-agent", {"type": "agent"}, [message("m_agent", "Dipanggil agen: {nama}")]),
]


def snapshot(*, optouts: list[str] | None = None) -> runtime_config.Snapshot:
    return runtime_config.Snapshot(
        available=True,
        automations=json.loads(json.dumps(RULES)),
        usage={"tenant_today": 0, "per_customer_24h": {"recipient-1": 0}},
        switches={"automation_enabled": True, "agent_paused": False},
        timezone=TZ_NAME,
        optouts=list(optouts or []),
        fetched_at=0.0,
    )


def due_item(
    run_id: str,
    rule_id: str,
    kind: str,
    step_id: str,
    due_at: datetime,
    *,
    skip_reason: str = "",
) -> dict:
    version = {
        "name": rule_id,
        "trigger": {"type": "request_new"},
        "steps": [
            {"id": "w_due", "type": "wait", "amount": 10, "unit": "menit"},
            message("m_due", "Lanjut"),
        ],
    }
    return {
        "id": run_id,
        "automation_id": rule_id,
        "trigger_type": "request_new",
        "trigger_ref": f"ref-{run_id}",
        "version": version,
        "resume": {"kind": kind, "step_id": step_id, "due_at": due_at.isoformat()},
        "variables": {"nama": "Sari"},
        "recipient": "recipient-1",
        "recipient_verified": True,
        "timezone": TZ_NAME,
        "skip_reason": skip_reason,
    }


def summarize(results) -> list[dict]:
    return [
        {
            "automation_id": item.get("automation_id"),
            "status": item.get("status"),
            "skipped_reason": item.get("skipped_reason"),
            "deferred_until": item.get("deferred_until"),
            "run_id": item.get("run_id"),
            "steps": item.get("steps"),
        }
        for item in results
    ]


def main(out_path: str, now: datetime) -> None:
    frozen = now
    quiet = frozen + QUIET_OFFSET
    _CLOCK["now"] = frozen
    reports: list[dict] = []

    def report(payload: dict) -> None:
        reports.append(json.loads(json.dumps(payload, default=str)))

    runs: list[dict] = []
    inbound: list[dict] = []

    def run(label: str, trigger) -> None:
        transport = FakeTransport()
        results = trigger(transport)
        runs.append({"label": label, "results": summarize(results), "calls": transport.calls})

    snap = snapshot()
    run(
        "request_new/10:00",
        lambda transport: request_event(
            TENANT, kind="request_new", request_id="req-1", variables={"nama": "Sari"},
            recipient="recipient-1", now=frozen, snapshot=snap, transport=transport, report=report,
        ),
    )
    run(
        "request_new/quiet-hours",
        lambda transport: request_event(
            TENANT, kind="request_new", request_id="req-quiet", variables={"nama": "Sari"},
            recipient="recipient-1", now=quiet, snapshot=snap, transport=transport, report=report,
        ),
    )
    run(
        "request_confirmed",
        lambda transport: request_event(
            TENANT, kind="request_confirmed", request_id="req-1", variables={"nama": "Sari"},
            recipient="recipient-1", now=frozen, snapshot=snap, transport=transport, report=report,
        ),
    )
    run(
        "call_ended",
        lambda transport: call_ended(
            TENANT, call_id="call-1", variables={"nama": "Sari", "nomor": "recipient-1"},
            outcome="all", now=frozen, snapshot=snap, transport=transport, report=report,
        ),
    )
    run(
        "agent_called",
        lambda transport: agent_called(
            TENANT, need_id="need-1", call_id="call-1", variables={"nama": "Sari"},
            recipient="recipient-1", now=frozen, snapshot=snap, transport=transport, report=report,
        ),
    )
    inbound.append(
        {
            "label": "inbound-stop",
            "decision": handle_inbound_stop(
                TENANT, "BERHENTI", recipient="recipient-1", snapshot=snap, report=report,
            ),
        }
    )
    inbound.append(
        {
            "label": "inbound-start",
            "decision": handle_inbound_stop(
                TENANT, "MULAI", recipient="recipient-1",
                snapshot=snapshot(optouts=["recipient-1"]), report=report,
            ),
        }
    )

    all_fire = sorted(
        {
            datetime.fromisoformat(item["deferred_until"])
            for run_ in runs
            for item in run_["results"]
            if item.get("deferred_until")
        }
    )
    horizon = frozen + timedelta(hours=24)
    next_fire_times = [
        moment.isoformat() for moment in all_fire if frozen <= moment < horizon
    ]

    due = [
        due_item("run-3", "auto-30h", "wait", "w_due", frozen + timedelta(hours=3)),
        due_item("run-1", "auto-10m", "wait", "w_due", frozen + timedelta(minutes=10)),
        due_item("run-4", "auto-8h", "defer", "m_due", frozen + timedelta(hours=8)),
        due_item("run-2", "auto-3h", "wait", "w_due", frozen + timedelta(hours=1)),
        due_item("run-5", "auto-call", "wait", "w_due", frozen + timedelta(hours=2),
                 skip_reason="global_off"),
    ]
    due_transport = FakeTransport()
    due_done = resume_due(
        TENANT,
        fetcher=lambda tenant: {"due": due},
        transport=due_transport,
        report=report,
        now=frozen,
        limit=10,
    )

    payload = {
        "clock": {"frozen": frozen.isoformat(), "quiet": quiet.isoformat(), "tz": TZ_NAME},
        "enabled": scheduler.enabled(),
        "rules": RULES,
        "runs": runs,
        "inbound": inbound,
        "reports": reports,
        "next_fire_times": next_fire_times,
        "all_fire_times": [moment.isoformat() for moment in all_fire],
        "due_order": [item.get("run_id") for item in due_done],
        "due_results": summarize(due_done),
        "due_calls": due_transport.calls,
    }
    Path(out_path).write_text(
        json.dumps(payload, indent=2, ensure_ascii=True, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out_path}: {len(runs)} runs, {len(due_done)} due jobs")


def _parse_now(raw: str) -> datetime:
    value = datetime.fromisoformat(raw)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_path", help="output JSON path")
    parser.add_argument(
        "--now",
        default=DEFAULT_NOW.isoformat(),
        help="frozen ISO-8601 clock for the whole run (default: %(default)s)",
    )
    args = parser.parse_args()
    main(args.out_path, _parse_now(args.now))
