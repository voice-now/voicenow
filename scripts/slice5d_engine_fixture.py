#!/usr/bin/env python3
"""Automation engine fixture for slice 5d: resulting actions and their order.

Run on two trees and compare byte for byte::

    python scripts/slice5d_engine_fixture.py artifacts/slice5d_engine_base.json
    python scripts/slice5d_engine_fixture.py artifacts/slice5d_engine_after.json
    cmp artifacts/slice5d_engine_base.json artifacts/slice5d_engine_after.json

Point it at another checkout with ``SLICE5D_ROOT``::

    SLICE5D_ROOT=/path/to/base python scripts/slice5d_engine_fixture.py out.json

Every case runs ``AutomationEngine`` (or the ``dry_run`` helper) with a frozen
clock, a fixed tenant timezone and a fake transport. The fixture records the run
result, the transport calls in the order the engine made them, and the transport
outcomes that produced them. No DB, no network, no wall clock: the JSON is the
engine's observable behaviour for a fixed set of trigger payloads.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("SLICE5D_ROOT") or Path(__file__).resolve().parent.parent).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

for _name in (
    "AUTOMATION_ENABLED", "AGENT_TZ", "AUTOMATION_QUIET_START", "AUTOMATION_QUIET_END",
    "AUTOMATION_DAILY_PER_TENANT", "AUTOMATION_DAILY_PER_CUSTOMER",
):
    os.environ.pop(_name, None)

from src.automation.engine import (  # noqa: E402
    MAX_RUN_DEPTH,
    AutomationEngine,
    Context,
    dry_run,
)

TZ = ZoneInfo("Asia/Makassar")
MORNING = datetime(2026, 3, 1, 2, 0, tzinfo=UTC)   # 10:00 WITA
QUIET = datetime(2026, 3, 1, 13, 30, tzinfo=UTC)   # 21:30 WITA


class FakeTransport:
    """Records the effects the engine asks for and returns fixed outcomes."""

    def __init__(
        self,
        *,
        whatsapp: str = "sent",
        whatsapp_reason: str = "",
        notify: str = "sent",
        notify_reason: str = "",
        webhook_status: str = "sent",
        webhook_reason: str = "",
        update: str = "done",
        issue_message_id: bool = True,
    ) -> None:
        self.calls: list[dict] = []
        self.whatsapp = whatsapp
        self.whatsapp_reason = whatsapp_reason
        self.notify = notify
        self.notify_reason = notify_reason
        self.webhook_status = webhook_status
        self.webhook_reason = webhook_reason
        self.update = update
        self.issue_message_id = issue_message_id

    def _call(self, channel: str, to: str, text: str) -> dict:
        self.calls.append({"channel": channel, "to": to, "text": text})
        return self.calls[-1]

    def send_whatsapp(self, recipient: str, text: str) -> dict:
        self._call("whatsapp", recipient, text)
        outcome = {"status": self.whatsapp}
        if self.issue_message_id and self.whatsapp in ("sent", "queued"):
            outcome["message_id"] = f"wamid.{len(self.calls):04d}"
        if self.whatsapp_reason:
            outcome["reason"] = self.whatsapp_reason
        return outcome

    def notify_team(self, text: str) -> dict:
        self._call("team", "", text)
        outcome = {"status": self.notify}
        if self.notify_reason:
            outcome["reason"] = self.notify_reason
        return outcome

    def webhook(self, url: str, payload: dict) -> dict:
        self._call("webhook", url, json.dumps(payload, sort_keys=True))
        outcome = {"status": self.webhook_status}
        if self.webhook_reason:
            outcome["reason"] = self.webhook_reason
        return outcome

    def update_request(self, request_id: str, status: str) -> dict:
        self._call("request", request_id, status)
        return {"status": self.update}


def ctx(**kwargs) -> Context:
    base = {"variables": {"nama": "Sari", "bisnis": "Villa Sari"}}
    base.update(kwargs)
    return Context(**base)


VERSION_FULL = {
    "name": "Alur penuh",
    "trigger": {"type": "request_new"},
    "steps": [
        {"id": "s_msg", "type": "message", "text": "Halo {nama}"},
        {"id": "s_notify", "type": "notify", "text": "Permintaan dari {nama}"},
        {"id": "s_update", "type": "update", "status": "confirmed"},
        {"id": "s_hook", "type": "webhook", "url": "https://hooks.example.test/automation"},
    ],
}

VERSION_BRANCH = {
    "name": "Cabang topik",
    "trigger": {"type": "request_new"},
    "steps": [
        {
            "id": "s_branch",
            "type": "branch",
            "var": "topik",
            "op": "eq",
            "value": "harga",
            "yes": [{"id": "s_yes", "type": "message", "text": "Harga: {harga}"}],
            "no": [{"id": "s_no", "type": "message", "text": "Topik lain: {topik}"}],
        },
        {"id": "s_tail", "type": "message", "text": "Selesai."},
    ],
}

VERSION_HOURS = {
    "name": "Jam buka",
    "trigger": {"type": "call_ended"},
    "steps": [
        {
            "id": "s_hours",
            "type": "hours",
            "yes": [{"id": "s_open", "type": "message", "text": "Kami buka."}],
            "no": [{"id": "s_closed", "type": "notify", "text": "Kami tutup."}],
        }
    ],
}

VERSION_ASK = {
    "name": "Tanya pelanggan",
    "trigger": {"type": "request_new"},
    "steps": [
        {
            "id": "s_ask",
            "type": "ask",
            "text": "Pilih tanggal?",
            "timeout": 2,
            "timeoutUnit": "jam",
            "yes": [{"id": "s_answered", "type": "message", "text": "Jawaban: {jawaban}"}],
        }
    ],
}

VERSION_WAIT = {
    "name": "Tunggu",
    "trigger": {"type": "request_new"},
    "steps": [
        {"id": "s_wait", "type": "wait", "amount": 30, "unit": "menit"},
        {"id": "s_after", "type": "message", "text": "Sudah menunggu."},
    ],
}

VERSION_WAIT_BEFORE = {
    "name": "Tunggu sebelum",
    "trigger": {"type": "request_new"},
    "steps": [
        {"id": "s_before", "type": "wait", "amount": 1, "unit": "jam",
         "mode": "before", "at": "10:00"},
        {"id": "s_after", "type": "message", "text": "Pengingat."},
    ],
}

VERSION_NESTED = {
    "name": "Panggil otomasi lain",
    "trigger": {"type": "request_new"},
    "steps": [
        {"id": "s_run", "type": "run", "target": "auto-nested"},
        {"id": "s_after_run", "type": "message", "text": "Setelah nested."},
    ],
}

AUTOMATIONS = [
    {
        "id": "auto-nested",
        "name": "Nested",
        "live": {
            "name": "Nested",
            "trigger": {"type": "request_new"},
            "steps": [{"id": "n_msg", "type": "message", "text": "Dari nested: {nama}"}],
        },
    }
]

VERSION_UNKNOWN = {
    "name": "Langkah asing",
    "trigger": {"type": "request_new"},
    "steps": [{"id": "s_bogus", "type": "bogus"}],
}

VERSION_UPDATE_NO_REQUEST = {
    "name": "Update tanpa permintaan",
    "trigger": {"type": "request_new"},
    "steps": [{"id": "s_update", "type": "update", "status": "cancelled"}],
}

VERSION_WEBHOOK_BLOCKED = {
    "name": "Webhook lokal",
    "trigger": {"type": "request_new"},
    "steps": [{"id": "s_hook", "type": "webhook", "url": "http://localhost:9/hook"}],
}


def case(
    name,
    version,
    *,
    context=None,
    transport=None,
    now=MORNING,
    dry_run_mode=False,
    answers=None,
    automations=None,
    depth=0,
    resume_from="",
    repeat_step=False,
    answer_lane=None,
):
    transport = transport or FakeTransport()
    if dry_run_mode:
        result, transport = dry_run(
            version,
            now=now,
            context=context or ctx(),
            answers=answers,
            automations=automations,
        )
    else:
        engine = AutomationEngine(
            transport,
            now=now,
            dry_run=False,
            answers=answers or {},
            automations=automations,
            depth=depth,
            tz=TZ,
        )
        result = engine.run(
            version,
            context or ctx(),
            resume_from=resume_from,
            repeat_step=repeat_step,
            answer_lane=answer_lane,
        )
    return {
        "name": name,
        "result": result.as_dict(),
        "ok": result.ok,
        "sent_customer_messages": result.sent_customer_messages(),
        "calls": transport.calls,
        "transport": {
            "whatsapp": getattr(transport, "whatsapp", "dry_run"),
            "notify": getattr(transport, "notify", "dry_run"),
            "webhook": getattr(transport, "webhook_status", "dry_run"),
            "update": getattr(transport, "update", "dry_run"),
        },
    }


def main(out_path: str) -> None:
    request_when = datetime(2026, 3, 2, 10, 0, tzinfo=TZ)
    cases = [
        case("full/send", VERSION_FULL, context=ctx(request_id="req-1", recipient="recipient-1")),
        case("full/quiet-hours", VERSION_FULL, context=ctx(), now=QUIET),
        case("full/opted-out", VERSION_FULL, context=ctx(opted_out=True)),
        case("full/agent-paused", VERSION_FULL, context=ctx(agent_paused=True)),
        case("full/unverified", VERSION_FULL, context=ctx(recipient_verified=False)),
        case("full/daily-cap", VERSION_FULL, context=ctx(sent_to_customer_24h=2)),
        case("branch/yes", VERSION_BRANCH, context=ctx(variables={"topik": "harga", "harga": "100"})),
        case("branch/no", VERSION_BRANCH, context=ctx(variables={"topik": "lain"})),
        case("hours/open", VERSION_HOURS, context=ctx(hours_open=True)),
        case("hours/closed", VERSION_HOURS, context=ctx(hours_open=False)),
        case("ask/answered", VERSION_ASK, answers={"s_ask": "besok"}),
        case("ask/answered-no-receipt", VERSION_ASK, answers={"s_ask": "besok"},
             transport=FakeTransport(issue_message_id=False)),
        case("ask/unanswered", VERSION_ASK),
        case("ask/send-failed", VERSION_ASK, transport=FakeTransport(whatsapp="failed")),
        case("message/queued", VERSION_FULL, transport=FakeTransport(whatsapp="queued")),
        case("message/unknown", VERSION_FULL, transport=FakeTransport(whatsapp="unknown")),
        case("notify/skipped", VERSION_FULL, transport=FakeTransport(notify="skipped", notify_reason="team_off")),
        case("wait/future", VERSION_WAIT),
        case("wait/past", {"name": "Tunggu nol", "trigger": {"type": "request_new"}, "steps": [
            {"id": "s_wait", "type": "wait", "amount": 0, "unit": "menit"},
            {"id": "s_after", "type": "message", "text": "Lanjut."},
        ]}),
        case("wait/before", VERSION_WAIT_BEFORE, context=ctx(request_when=request_when)),
        case("wait/before-unverified", VERSION_WAIT_BEFORE),
        case("run/nested", VERSION_NESTED, automations=AUTOMATIONS),
        case("run/missing", {"name": "x", "steps": [{"id": "s_run", "type": "run", "target": "absent"}]}),
        case("run/depth-limit", VERSION_NESTED, automations=AUTOMATIONS, depth=MAX_RUN_DEPTH + 1),
        case("dry-run/full", VERSION_FULL, dry_run_mode=True),
        case("dry-run/ask-unanswered", VERSION_ASK, dry_run_mode=True),
        case("resume/branch-yes", VERSION_BRANCH, context=ctx(variables={"topik": "harga", "harga": "100"}),
             resume_from="s_yes"),
        case("resume/repeat", VERSION_BRANCH, resume_from="s_branch", repeat_step=True),
        case("resume/answer-lane-no", VERSION_ASK, resume_from="s_ask", answer_lane="no"),
        case("unknown-step", VERSION_UNKNOWN),
        case("update/no-request", VERSION_UPDATE_NO_REQUEST),
        case("webhook/ok", VERSION_FULL),
        case("webhook/blocked", VERSION_WEBHOOK_BLOCKED),
        case("webhook/failed", VERSION_FULL, transport=FakeTransport(webhook_status="failed")),
        case("update/failed", VERSION_FULL, context=ctx(request_id="req-1"),
             transport=FakeTransport(update="failed")),
    ]
    payload = {
        "clock": {"morning": MORNING.isoformat(), "quiet": QUIET.isoformat(), "tz": str(TZ)},
        "cases": cases,
    }
    Path(out_path).write_text(
        json.dumps(payload, indent=2, ensure_ascii=True, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out_path}: {len(cases)} cases")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(f"usage: {Path(__file__).name} <output.json>", file=sys.stderr)
        raise SystemExit(2)
    main(sys.argv[1])
