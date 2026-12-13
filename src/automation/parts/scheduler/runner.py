"""The run loop: match active automations to a trigger, run them and report.

Imported by ``src.automation.scheduler``; see the package docstring of
``src.automation.parts.scheduler``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from src.automation import guards
from src.automation import runtime_config as config_mod
from src.automation.delivery import WorkflowTransport, fingerprint
from src.automation.host_transport import HostTransport

import src.automation.scheduler as _facade  # late-bound patch seam
from src.automation import engine as engine_mod  # annotation only
from src.automation.parts.scheduler.settings import (
    ReportFn,
    TriggerInput,
    _seen_key,
)


def handle(
    payload: TriggerInput,
    *,
    snapshot: config_mod.Snapshot | None = None,
    transport: HostTransport | None = None,
    report: ReportFn | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Jalankan semua otomasi aktif yang pemicunya cocok. Return ringkasan per otomasi."""
    if not payload.tenant_id:
        return []
    if not guards.global_enabled():
        return []
    snap = snapshot if snapshot is not None else config_mod.snapshot(payload.tenant_id)
    if not snap.available:
        # Fail-closed: tanpa snapshot, tidak ada otomasi yang dijalankan.
        return []
    candidates = snap.for_trigger(
        payload.trigger_type, need=payload.need_id, outcome=payload.outcome
    )
    if not candidates:
        return []

    switches = snap.switches or {}
    if switches.get("automation_enabled") is False:
        return []
    if str(switches.get("status") or "") == "suspended":
        return []

    report = report or _facade._default_report()
    moment = now or _facade._now()
    # Jam tenang memakai zona waktu tenant (Pengetahuan → AGENT_TZ → Asia/Makassar).
    tz = guards.tenant_timezone(snap.timezone)
    results: list[dict[str, Any]] = []

    for item in candidates:
        item_id = str(item.get("id") or "")
        version = item.get("version") if isinstance(item.get("version"), dict) else {}
        if not item_id or not version.get("steps") or (payload.automation_id and item_id != payload.automation_id):
            continue
        key = _seen_key(item_id, payload.trigger_ref)
        if payload.trigger_ref and _facade._already_ran(key):
            results.append({"automation_id": item_id, "status": "skipped",
                            "skipped_reason": "already_ran"})
            continue

        context = _facade.engine_mod.Context(
            variables=dict(payload.variables),
            request_id=payload.request_id,
            recipient=payload.recipient,
            recipient_verified=payload.recipient_verified,
            # D-C: nomor yang sudah mengirim BERHENTI/STOP tidak dikirimi lagi.
            opted_out=snap.is_opted_out(payload.recipient) if payload.recipient else False,
            tenant_enabled=True,
            agent_paused=bool(switches.get("agent_paused")),
            automation_active=True,
            sent_to_tenant_today=snap.sent_to_tenant_today(),
            sent_to_customer_24h=snap.sent_to_customer_24h(payload.recipient) if payload.recipient else 0,
            request_when=payload.request_when,
            hours_open=payload.hours_open,
        )
        runtime = transport or WorkflowTransport(payload.tenant_id, item_id, payload.trigger_type,
                                                payload.trigger_ref, version, context.variables)
        runner = _facade.engine_mod.AutomationEngine(
            runtime, now=moment, dry_run=False, automations=snap.automations, tz=tz
        )
        if transport is None and not _facade.version_mod.live_steps_supported(version):
            result = _facade.engine_mod.RunResult('skipped', skipped_reason='unsupported_live_step')
        else:
            result = runner.run(_facade.version_mod.normalize_version(version), context)

        if payload.trigger_ref:
            _facade._mark_ran(key)
        summary = {
            "automation_id": item_id,
            "name": str(version.get("name") or ""),
            "status": result.status,
            "skipped_reason": result.skipped_reason,
            "steps": [s.as_dict() for s in result.steps],
            "deferred_until": _facade._due_of(result.resume),
        }
        results.append(summary)
        if result.resume:
            result.resume['revision'] = fingerprint(version)
        _facade._report_run(report, payload, item_id, result)
    return results


def _report_run(report: ReportFn, payload: TriggerInput, item_id: str,
                result: engine_mod.RunResult) -> None:
    """Kirim hasil eksekusi ke control plane (log jalan + catatan kirim)."""
    sends: list[dict[str, Any]] = []
    for step in result.steps:
        if step.type in ("message", "ask"):
            sends.append({
                "channel": "whatsapp",
                "recipient": payload.recipient,
                "step_id": step.id,
                "status": _facade._reported_send_status(step),
                "reason": step.reason,
            })
        elif step.type == "notify":
            sends.append({
                "channel": "email",
                "recipient": "",
                "step_id": step.id,
                "status": "sent" if step.status == "done" else "failed",
                "reason": step.reason,
            })
    resume = result.resume or {}
    try:
        report({
            "tenant_id": payload.tenant_id,
            "automation_id": item_id,
            "trigger_type": payload.trigger_type,
            "trigger_ref": payload.trigger_ref,
            "status": result.status,
            "skipped_reason": result.skipped_reason or None,
            "steps": [s.as_dict() for s in result.steps],
            "sends": sends,
            # Antrean tahan restart: kapan dan dari langkah mana melanjutkan.
            "resume_at": _facade._due_of(resume) if resume.get("kind") in ("wait", "defer") else None,
            "resume": resume or None,
            "variables": dict(payload.variables),
        })
    except Exception:  # noqa: BLE001 — laporan tidak boleh mengubah hasil kirim
        pass


# --------------------------------------------------------------- pemicu -----


def _reported_send_status(step) -> str:
    if step.status == 'queued':
        return 'deferred'
    if step.reason == 'unknown':
        return 'unknown'
    return {'done': 'sent', 'skipped': 'skipped', 'waiting': 'deferred'}.get(step.status, 'failed')
