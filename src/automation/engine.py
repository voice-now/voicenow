"""Mesin otomasi (D-19, D-C). Satu eksekutor untuk uji (dry-run) dan jalan nyata.

Pemisahan yang disengaja:

- **Uji (dry-run)** tidak pernah memanggil `transport`. Semua langkah dicatat
  sebagai "akan berjalan" beserta teks yang sudah diisi variabel contoh. Diuji
  dari log pengirim, bukan dari janji di UI (acceptance F5).
- **Jalan nyata** memanggil `transport` yang disediakan pemanggil (container
  tenant). Semua keputusan kirim ke pelanggan lewat `src.automation.guards`.

Langkah `wait` tidak diblokir di mesin: hasil `waiting` membawa titik lanjut
(`resume`) yang disimpan pemanggil ke `automation_runs`, sehingga restart
melanjutkan alih-alih mengulang. Kedalaman `run` dibatasi 3 untuk mencegah
lingkaran.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Protocol

from src.automation import guards
from src.automation.version import compare, fill, walk

MAX_RUN_DEPTH = 3
DEFAULT_ASK_TIMEOUT = timedelta(hours=6)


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


class AutomationEngine:
    """Eksekutor satu versi otomasi untuk satu kejadian."""

    def __init__(
        self,
        transport: Transport,
        *,
        now: datetime,
        dry_run: bool = False,
        answers: dict[str, str] | None = None,
        automations: list[dict[str, Any]] | None = None,
        depth: int = 0,
        tz=None,
    ) -> None:
        self.transport = transport
        self.now = now
        self.dry_run = dry_run
        self.answers = answers or {}
        self.automations = automations or []
        self.depth = depth
        # Zona waktu tenant untuk jam tenang dan penjadwalan (UTC di dalam `now`).
        self.tz = tz

    # -- publik --------------------------------------------------------

    def run(
        self,
        version: dict[str, Any],
        context: Context | None = None,
        *,
        resume_from: str = "",
        repeat_step: bool = False,
        answer_lane: str | None = None,
    ) -> RunResult:
        """Jalankan satu versi otomasi.

        `resume_from` = id langkah `wait` yang sudah jatuh tempo (antrean tahan
        restart): langkah itu dan semua sebelumnya dilewati supaya kiriman yang
        sudah terjadi tidak diulang. Posisi dalam cabang menyertakan langkah
        sesudah cabang tersebut di alur utama.
        """
        ctx = context or Context()
        result = RunResult(status="done", variables=dict(ctx.variables))
        if self.depth > MAX_RUN_DEPTH:
            result.status = "skipped"
            result.skipped_reason = "depth_limit"
            return result
        steps = version.get("steps") or []
        if resume_from:
            cursor = _continuation(steps, resume_from)
            if cursor is None:
                return result
            selected, tail = cursor
            if answer_lane in ('yes', 'no'):
                steps = (selected.get(answer_lane) or []) + tail
            else:
                steps = ([selected] if repeat_step else []) + tail
        self._run_steps(steps, ctx, result)
        return result

    # -- internal ------------------------------------------------------

    def _run_steps(self, steps: list[dict[str, Any]], ctx: Context,
                   result: RunResult) -> bool:
        """Jalankan urutan langkah. Return False bila eksekusi harus berhenti."""
        for step in steps:
            if result.status in ("waiting", "skipped", "failed"):
                return False
            self._run_step(step, ctx, result)
        return True

    def _run_step(self, step: dict[str, Any], ctx: Context, result: RunResult) -> None:
        kind = str(step.get("type") or "")
        step_id = str(step.get("id") or "")
        select_step = getattr(self.transport, 'select_step', None)
        if select_step is not None:
            select_step(step)
        handler = getattr(self, f"_step_{kind}", None)
        if handler is None:
            result.steps.append(
                StepResult(step_id, kind, "failed", reason="jenis_langkah_tidak_dikenal")
            )
            result.status = "failed"
            return
        handler(step, ctx, result)

    # -- langkah -------------------------------------------------------

    def _step_message(self, step, ctx, result) -> None:
        text = fill(step.get("text"), ctx.variables)
        if self.dry_run:
            result.steps.append(StepResult(str(step.get("id") or ""), "message", "done", text=text))
            self.transport.send_whatsapp(ctx.recipient, text)
            return
        decision = guards.decide(
            now=self.now,
            tz=self.tz,
            automation_active=ctx.automation_active,
            tenant_enabled=ctx.tenant_enabled,
            agent_paused=ctx.agent_paused,
            recipient_verified=ctx.recipient_verified,
            opted_out=ctx.opted_out,
            sent_to_tenant_today=ctx.sent_to_tenant_today,
            sent_to_customer_24h=ctx.sent_to_customer_24h,
        )
        if decision.action == "skip":
            result.steps.append(
                StepResult(str(step.get("id") or ""), "message", "skipped",
                           reason=decision.reason, text=text)
            )
            result.status = "skipped"
            result.skipped_reason = decision.reason
            return
        if decision.action == "defer":
            result.steps.append(
                StepResult(str(step.get("id") or ""), "message", "waiting",
                           reason=decision.reason, text=text,
                           defer_until=decision.defer_until.isoformat() if decision.defer_until else "")
            )
            result.status = "waiting"
            result.resume = {
                "kind": "defer",
                "reason": decision.reason,
                "at": decision.defer_until.isoformat() if decision.defer_until else "",
                "step_id": step.get("id"),
            }
            return
        outcome = self.transport.send_whatsapp(ctx.recipient, text) or {}
        status = str(outcome.get("status") or "unknown")
        result.steps.append(
            StepResult(str(step.get("id") or ""), "message",
                       {"sent": "done", "queued": "queued", "skipped": "skipped"}.get(status, "failed"),
                       text=text, reason=str(outcome.get("reason") or ("" if status in ("sent", "queued") else status)))
        )
        ctx.sent_to_tenant_today += 1
        ctx.sent_to_customer_24h += 1
        if status == "unknown":
            # D-13: hasil unknown tidak dikirim ulang otomatis; hentikan eksekusi.
            result.status = "failed"
            result.steps[-1].reason = "unknown"
        elif status == "skipped":
            result.status = "skipped"
            result.skipped_reason = str(outcome.get('reason') or 'skipped')
        elif status not in ("sent", "queued", "dry_run"):
            result.status = "failed"

    def _step_ask(self, step, ctx, result) -> None:
        text = fill(step.get("text"), ctx.variables)
        step_id = str(step.get("id") or "")
        answer = self.answers.get(step_id)
        if self.dry_run:
            result.steps.append(
                StepResult(step_id, "ask", "done", text=text,
                           detail=f"jawaban uji: {answer}" if answer is not None else "menunggu jawaban uji")
            )
            if answer is None:
                # Uji berhenti di pertanyaan tanpa jawaban; UI meminta jawaban pelanggan.
                result.status = "waiting"
                result.resume = {"kind": "ask", "step_id": step_id, "text": text}
                return
            ctx.variables["jawaban"] = answer
            self.transport.send_whatsapp(ctx.recipient, text)
        else:
            decision = guards.decide(
                now=self.now,
                tz=self.tz,
                automation_active=ctx.automation_active,
                tenant_enabled=ctx.tenant_enabled,
                agent_paused=ctx.agent_paused,
                recipient_verified=ctx.recipient_verified,
                opted_out=ctx.opted_out,
                sent_to_tenant_today=ctx.sent_to_tenant_today,
                sent_to_customer_24h=ctx.sent_to_customer_24h,
            )
            if decision.action == 'defer':
                at = decision.defer_until.isoformat()
                result.steps.append(StepResult(step_id, 'ask', 'waiting', text=text,
                                               reason=decision.reason, defer_until=at))
                result.status = 'waiting'
                result.resume = {'kind': 'defer', 'step_id': step_id, 'at': at, 'reason': decision.reason}
                return
            if decision.action != "send":
                result.steps.append(
                    StepResult(step_id, "ask", "skipped", reason=decision.reason, text=text)
                )
                result.status = "skipped"
                result.skipped_reason = decision.reason
                return
            outcome = self.transport.send_whatsapp(ctx.recipient, text) or {}
            if outcome.get('message_id') and outcome.get('status') in ('queued', 'sent'):
                accepted = outcome['status'] == 'sent'
                result.steps.append(StepResult(step_id, 'ask', 'waiting' if accepted else 'queued', text=text,
                                               detail='menunggu jawaban' if accepted else 'menunggu bukti pengiriman'))
                result.status = 'waiting'
                result.resume = {'kind': 'question', 'step_id': step_id, 'message_id': outcome['message_id'],
                                 'due_at': (self.now + timedelta(seconds=15)).isoformat()}
                return
            if outcome.get('status') != 'sent':
                result.status = 'skipped' if outcome.get('status') == 'skipped' else 'failed'
                reason = str(outcome.get('reason') or outcome.get('status') or 'unknown')
                if result.status == 'skipped':
                    result.skipped_reason = reason
                result.steps.append(StepResult(step_id, 'ask', result.status, text=text, reason=reason))
                return
            ctx.sent_to_tenant_today += 1
            ctx.sent_to_customer_24h += 1
            if answer is None:
                timeout = _ask_timeout(step)
                result.steps.append(StepResult(step_id, "ask", "waiting", text=text))
                result.status = "waiting"
                result.resume = {
                    "kind": "ask",
                    "step_id": step_id,
                    "sent_at": self.now.isoformat(),
                    "due_at": (self.now + timeout).isoformat(),
                }
                return
            ctx.variables["jawaban"] = answer
            result.steps.append(StepResult(step_id, "ask", "done", text=text,
                                           detail=f"jawaban: {answer}"))
        # jawaban masuk: jalur "dijawab"
        self._run_steps(step.get("yes") or [], ctx, result)

    def _step_notify(self, step, ctx, result) -> None:
        text = fill(step.get("text"), ctx.variables)
        if self.dry_run:
            result.steps.append(StepResult(str(step.get("id") or ""), "notify", "done", text=text))
            self.transport.notify_team(text)
            return
        outcome = self.transport.notify_team(text) or {}
        status = str(outcome.get("status") or "unknown")
        if status == 'skipped':
            result.skipped_reason = str(outcome.get('reason') or 'skipped')
            result.steps.append(StepResult(str(step.get('id') or ''), 'notify', 'skipped', text=text, reason=result.skipped_reason))
            result.status = 'skipped'
            return
        result.steps.append(
            StepResult(str(step.get("id") or ""), "notify",
                       "done" if status in ("sent", "queued") else "failed",
                       text=text, reason="" if status in ("sent", "queued") else status)
        )
        if status not in ("sent", "queued"):
            result.status = "failed"

    def _step_wait(self, step, ctx, result) -> None:
        step_id = str(step.get("id") or "")
        due = self._wait_due(step, ctx)
        if self.dry_run:
            result.steps.append(
                StepResult(step_id, "wait", "skipped", detail="dilewati saat uji",
                           text=due.isoformat() if due else "")
            )
            return
        if due is None and step.get('mode') == 'before':
            result.steps.append(StepResult(step_id, 'wait', 'skipped', reason='request_date_unverified'))
            result.status = 'skipped'
            result.skipped_reason = 'request_date_unverified'
            return
        if due is None or due <= self.now:
            result.steps.append(StepResult(step_id, "wait", "done", detail="tidak perlu menunggu"))
            return
        result.steps.append(StepResult(step_id, "wait", "waiting",
                                       detail="menunggu", text=due.isoformat()))
        result.status = "waiting"
        result.resume = {"kind": "wait", "step_id": step_id, "due_at": due.isoformat()}

    def _wait_due(self, step: dict[str, Any], ctx: Context) -> datetime | None:
        try:
            amount = float(step.get("amount") or 0)
        except (TypeError, ValueError):
            return None
        unit = str(step.get("unit") or "menit")
        delta = {
            "menit": timedelta(minutes=amount),
            "jam": timedelta(hours=amount),
            "hari": timedelta(days=amount),
        }.get(unit)
        if delta is None:
            return None
        if step.get("mode") == "before":
            if ctx.request_when is None:
                return None
            at = str(step.get("at") or "10:00")
            try:
                hour, minute = (int(part) for part in at.split(":", 1))
            except (ValueError, TypeError):
                hour, minute = 10, 0
            target = (ctx.request_when - delta).replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            return target
        return self.now + delta

    def _step_branch(self, step, ctx, result) -> None:
        var = str(step.get("var") or "")
        got = ctx.variables.get(var)
        matched = compare(got, str(step.get("op") or "eq"), step.get("value"))
        result.steps.append(
            StepResult(str(step.get("id") or ""), "branch", "done",
                       detail=f"{var}={got!r} → {'ya' if matched else 'tidak'}")
        )
        self._run_steps((step.get("yes") if matched else step.get("no")) or [], ctx, result)

    def _step_hours(self, step, ctx, result) -> None:
        open_now = bool(ctx.hours_open)
        result.steps.append(
            StepResult(str(step.get("id") or ""), "hours", "done",
                       detail="dalam jam buka" if open_now else "di luar jam buka")
        )
        self._run_steps((step.get("yes") if open_now else step.get("no")) or [], ctx, result)

    def _step_update(self, step, ctx, result) -> None:
        status = str(step.get("status") or "cancelled")
        step_id = str(step.get("id") or "")
        if not ctx.request_id and not self.dry_run:
            result.steps.append(StepResult(step_id, "update", "skipped",
                                           reason="tanpa_permintaan"))
            return
        if self.dry_run:
            result.steps.append(StepResult(step_id, "update", "done", detail=status))
            return
        outcome = self.transport.update_request(ctx.request_id, status) or {}
        ok = str(outcome.get("status") or "done") in ("done", "ok", "updated")
        result.steps.append(
            StepResult(step_id, "update", "done" if ok else "failed", detail=status,
                       reason="" if ok else str(outcome.get("status") or "gagal"))
        )
        if not ok:
            result.status = "failed"

    def _step_webhook(self, step, ctx, result) -> None:
        from src.automation.webhook import url_is_allowed

        url = str(step.get("url") or "")
        step_id = str(step.get("id") or "")
        allowed, reason = url_is_allowed(url)
        if not allowed:
            result.steps.append(StepResult(step_id, "webhook", "failed", reason=reason))
            result.status = "failed"
            return
        if self.dry_run:
            result.steps.append(StepResult(step_id, "webhook", "done", text=url,
                                           detail="tidak dikirim saat uji"))
            self.transport.webhook(url, ctx.variables)
            return
        outcome = self.transport.webhook(url, ctx.variables) or {}
        ok = str(outcome.get("status") or "sent") in ("sent", "ok")
        result.steps.append(
            StepResult(step_id, "webhook", "done" if ok else "failed", text=url,
                       reason="" if ok else str(outcome.get("status") or "gagal"))
        )
        if not ok:
            result.status = "failed"

    def _step_run(self, step, ctx, result) -> None:
        from src.automation.version import normalize_version

        target_id = str(step.get("target") or "")
        step_id = str(step.get("id") or "")
        target = next((a for a in self.automations if a.get("id") == target_id), None)
        if target is None:
            result.steps.append(StepResult(step_id, "run", "failed", reason="tujuan_tidak_ada"))
            result.status = "failed"
            return
        if self.depth + 1 > MAX_RUN_DEPTH:
            result.steps.append(StepResult(step_id, "run", "skipped", reason="depth_limit"))
            return
        nested = AutomationEngine(
            self.transport, now=self.now, dry_run=self.dry_run, answers=self.answers, tz=self.tz,
            automations=self.automations, depth=self.depth + 1,
        )
        version = normalize_version(target.get("live") or target.get("draft") or {})
        nested_result = nested.run(version, ctx)
        result.steps.append(
            StepResult(step_id, "run", "done" if nested_result.ok else "failed",
                       detail=str(target.get("name") or target_id),
                       reason="" if nested_result.ok else nested_result.status)
        )
        result.steps.extend(nested_result.steps)
        if not nested_result.ok:
            result.status = "failed"


def _ask_timeout(step: dict[str, Any]) -> timedelta:
    try:
        amount = float(step.get("timeout") or 0)
    except (TypeError, ValueError):
        return DEFAULT_ASK_TIMEOUT
    unit = str(step.get("timeoutUnit") or "jam")
    delta = {"menit": timedelta(minutes=amount), "jam": timedelta(hours=amount),
             "hari": timedelta(days=amount)}.get(unit)
    return delta if delta is not None and delta > timedelta(0) else DEFAULT_ASK_TIMEOUT


def dry_run(
    version: dict[str, Any],
    *,
    now: datetime,
    context: Context | None = None,
    answers: dict[str, str] | None = None,
    automations: list[dict[str, Any]] | None = None,
) -> tuple[RunResult, DryRunTransport]:
    """Uji interaktif: tidak pernah mengirim apa pun."""
    transport = DryRunTransport()
    engine = AutomationEngine(
        transport, now=now, dry_run=True, answers=answers, automations=automations
    )
    return engine.run(version, context), transport


__all__ = [
    "AutomationEngine", "Context", "DryRunTransport", "MAX_RUN_DEPTH",
    "RunResult", "StepResult", "Transport", "dry_run", "walk",
]
_ = Callable  # dipertahankan agar tipe Transport mudah diganti di test
