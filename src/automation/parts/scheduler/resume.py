"""Restart-safe resume of waiting and deferred runs.

Imported by ``src.automation.scheduler``; see the package docstring of
``src.automation.parts.scheduler``.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Callable

from src.automation import guards
from src.automation.delivery import WorkflowTransport, fingerprint
from src.automation.host_transport import HostTransport

import src.automation.scheduler as _facade  # late-bound patch seam
from src.automation.parts.scheduler.settings import ReportFn


def resume_due(
    tenant_id: str,
    *,
    fetcher: Callable[[str], dict[str, Any] | None] | None = None,
    transport: HostTransport | None = None,
    report: ReportFn | None = None,
    now: datetime | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Lanjutkan eksekusi `waiting` yang sudah jatuh tempo (antrean tahan restart).

    Membaca dari control plane, bukan dari memori proses: restart container tidak
    menghilangkan antrean. Transport dan laporan bisa diinjek untuk pengujian.
    """
    if not tenant_id or not guards.global_enabled():
        return []
    moment = now or _facade._now()
    payload = (fetcher or _facade._default_due_fetcher)(tenant_id)
    if not isinstance(payload, dict):
        return []
    if payload.get('pending_effects'):
        from src.automation.delivery import reconcile_receipts

        reconcile_receipts(tenant_id, payload['pending_effects'], moment)
    due = payload.get("due") if isinstance(payload.get("due"), list) else []
    report = report or _facade._default_report()
    done: list[dict[str, Any]] = []

    for item in due[:limit]:
        if not isinstance(item, dict):
            continue
        run_id = str(item.get("id") or "")
        version = item.get("version") if isinstance(item.get("version"), dict) else {}
        resume = item.get("resume") if isinstance(item.get("resume"), dict) else {}
        step_id = str(resume.get("step_id") or "")
        if not run_id or not step_id or not version.get("steps"):
            continue
        # `wait`: langkah tunggu dilewati, eksekusi lanjut sesudahnya.
        # `defer` (jam tenang): pesannya BELUM terkirim, jadi langkah itu diulang.
        kind = resume.get('kind')
        skip_to = step_id if kind in ('wait', 'defer') else ''
        variables = item.get("variables") if isinstance(item.get("variables"), dict) else {}
        tz = guards.tenant_timezone(str(item.get('timezone') or ''))
        request_when = None
        if variables.get('_request_date'):
            try:
                request_when = datetime.fromisoformat(str(variables['_request_date'])).replace(tzinfo=tz)
            except ValueError:
                pass
        context = _facade.engine_mod.Context(
            variables=dict(variables),
            request_when=request_when,
            recipient=str(item.get("recipient") or ""),
            recipient_verified=bool(item.get("recipient_verified", False)),
            sent_to_tenant_today=int(item.get("sent_to_tenant_today") or 0),
            sent_to_customer_24h=int(item.get("sent_to_customer_24h") or 0),
            opted_out=bool(item.get("opted_out")),
        )
        runtime = transport or WorkflowTransport(tenant_id, str(item.get('automation_id') or ''),
                                                str(item.get('trigger_type') or ''), str(item.get('trigger_ref') or ''),
                                                version, context.variables)
        runner = _facade.engine_mod.AutomationEngine(
            runtime, now=moment, dry_run=False,
            tz=guards.tenant_timezone(str(item.get("timezone") or "")),
        )
        if item.get('skip_reason'):
            result = _facade.engine_mod.RunResult('skipped', skipped_reason=str(item['skip_reason']))
        elif transport is None and not _facade.version_mod.live_steps_supported(version):
            result = _facade.engine_mod.RunResult('skipped', skipped_reason='unsupported_live_step')
        elif kind == 'question':
            result = _facade._resume_question(tenant_id, resume, runner, version, context, moment)
        else:
            result = runner.run(version, context, resume_from=skip_to, repeat_step=kind == 'defer')
        if result.resume:
            result.resume['revision'] = fingerprint(version)
        done.append({
            "run_id": run_id,
            "automation_id": str(item.get("automation_id") or ""),
            "status": result.status,
            "steps": [step.as_dict() for step in result.steps],
        })
        try:
            report({
                "tenant_id": tenant_id,
                "run_id": run_id,
                "worker_lease": item.get('worker_lease'),
                "skipped_reason": result.skipped_reason or None,
                "automation_id": str(item.get("automation_id") or ""),
                "trigger_type": str(item.get("trigger_type") or "wait"),
                "trigger_ref": str(item.get("trigger_ref") or ""),
                "status": result.status,
                "steps": [step.as_dict() for step in result.steps],
                "sends": [
                    {
                        "channel": "whatsapp" if step.type in ("message", "ask") else "email",
                        "recipient": context.recipient if step.type in ("message", "ask") else "",
                        "step_id": step.id,
                        "status": _facade._reported_send_status(step),
                        "reason": step.reason,
                    }
                    for step in result.steps
                    if step.type in ("message", "ask", "notify")
                ],
                "resume_at": _facade._due_of(result.resume) or None,
                "resume": result.resume,
                "variables": dict(context.variables),
            })
        except Exception:  # noqa: BLE001 — laporan tidak boleh membatalkan pengiriman
            pass
    return done


def _resume_question(tenant, resume, runner, version, context, moment):
    from src import inbox_state, storage
    from src.automation import questions

    with storage._conn() as c, inbox_state.tenant_lock(c, tenant), c:
        progress = questions.progress(c, tenant, str(resume.get('message_id') or ''), moment)
    state = progress['status']
    if state in ('pending', 'awaiting'):
        return _facade.engine_mod.RunResult('waiting', resume={**resume,
            'due_at': (moment + timedelta(seconds=15)).isoformat(), 'question_state': state})
    if state not in ('answered','timeout') or context.opted_out:
        return _facade.engine_mod.RunResult('skipped', skipped_reason='question_' + ('opted_out' if context.opted_out else state))
    if state == 'answered':
        context.variables['jawaban'] = progress['answer']
    else:
        context.variables.pop('jawaban', None)
        context.variables['_question_timeout'] = True
    return runner.run(version, context, resume_from=resume['step_id'], answer_lane='yes' if state == 'answered' else 'no')


def _default_due_fetcher(tenant_id: str) -> dict[str, Any] | None:
    """D-24: tidak ada antrean di container; pemanggil menyuntikkan fetcher sendiri."""
    return None
