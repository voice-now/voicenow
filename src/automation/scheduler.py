"""Penjadwal otomasi di container tenant (D-19 §4, K18).

Menyambungkan pemicu nyata ke mesin:

| Pemicu | Titik panggil |
|---|---|
| `call_ended` | akhir panggilan (`handle_call_ended`) |
| `call_dropped` | pelanggan menutup sebelum selesai |
| `request_new` / `request_confirmed` / `request_done` | saat permintaan dicatat/diubah |
| `agent` | dipanggil Alur agen setelah tindak lanjut kebutuhan |

Prinsip yang dipegang di sini:

- **Fail-closed.** Snapshot otomasi tidak terbaca → tidak ada yang dijalankan.
- **Tidak pernah melempar.** Otomasi adalah efek samping; kegagalannya tidak boleh
  membuat panggilan atau pencatatan permintaan gagal.
- **Idempotensi per kejadian.** `trigger_ref` (id panggilan/permintaan + penanda)
  diteruskan ke control plane, yang menolak baris ganda; mesin juga menolak
  eksekusi berulang dalam proses ini.
- **Satu tempat untuk pengaman D-C.** Hitungan pemakaian datang dari snapshot
  (control plane), jadi batas harian berlaku lintas restart container.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from src.automation import engine as engine_mod
from src.automation import guards
from src.automation import runtime_config as config_mod
from src.automation import version as version_mod
# D-24: transport container dihapus; tipe transport kini host-side.
from src.automation.host_transport import HostTransport
from src.automation.delivery import WorkflowTransport, fingerprint

ReportFn = Callable[[dict[str, Any]], dict[str, Any] | None]

_SEEN: dict[str, float] = {}
_SEEN_MAX = 2048


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _default_report() -> ReportFn:
    """D-24: bridge container dihapus — laporan efek dicatat sebagai log host."""

    def report(payload: dict[str, Any]) -> dict[str, Any] | None:
        print(f"[automation] report {str(payload.get('key') or '')}", file=__import__("sys").stderr)
        return None

    return report


@dataclass
class TriggerInput:
    """Data kejadian yang memicu otomasi (variabel template + identitas)."""

    trigger_type: str
    tenant_id: str
    trigger_ref: str = ""
    variables: dict[str, Any] = field(default_factory=dict)
    request_id: str = ""
    recipient: str = ""
    recipient_verified: bool = True
    need_id: str = ""
    automation_id: str = ""
    outcome: str = ""
    request_when: datetime | None = None
    hours_open: bool | None = None


def _due_of(resume: dict[str, Any] | None) -> str:
    """Kapan eksekusi harus dilanjutkan. `wait` memakai due_at, `defer` memakai at."""
    if not isinstance(resume, dict):
        return ""
    return str(resume.get("due_at") or resume.get("at") or "")


def _seen_key(item_id: str, trigger_ref: str) -> str:
    return f"{item_id}:{trigger_ref}"


def _already_ran(key: str) -> bool:
    if key in _SEEN:
        return True
    if len(_SEEN) >= _SEEN_MAX:
        for old in list(_SEEN)[: _SEEN_MAX // 4]:
            _SEEN.pop(old, None)
    return False


def _mark_ran(key: str) -> None:
    _SEEN[key] = _now().timestamp()


def reset_seen() -> None:
    _SEEN.clear()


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

    report = report or _default_report()
    moment = now or _now()
    # Jam tenang memakai zona waktu tenant (Pengetahuan → AGENT_TZ → Asia/Makassar).
    tz = guards.tenant_timezone(snap.timezone)
    results: list[dict[str, Any]] = []

    for item in candidates:
        item_id = str(item.get("id") or "")
        version = item.get("version") if isinstance(item.get("version"), dict) else {}
        if not item_id or not version.get("steps") or (payload.automation_id and item_id != payload.automation_id):
            continue
        key = _seen_key(item_id, payload.trigger_ref)
        if payload.trigger_ref and _already_ran(key):
            results.append({"automation_id": item_id, "status": "skipped",
                            "skipped_reason": "already_ran"})
            continue

        context = engine_mod.Context(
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
        runner = engine_mod.AutomationEngine(
            runtime, now=moment, dry_run=False, automations=snap.automations, tz=tz
        )
        if transport is None and not version_mod.live_steps_supported(version):
            result = engine_mod.RunResult('skipped', skipped_reason='unsupported_live_step')
        else:
            result = runner.run(version_mod.normalize_version(version), context)

        if payload.trigger_ref:
            _mark_ran(key)
        summary = {
            "automation_id": item_id,
            "name": str(version.get("name") or ""),
            "status": result.status,
            "skipped_reason": result.skipped_reason,
            "steps": [s.as_dict() for s in result.steps],
            "deferred_until": _due_of(result.resume),
        }
        results.append(summary)
        if result.resume:
            result.resume['revision'] = fingerprint(version)
        _report_run(report, payload, item_id, result)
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
                "status": _reported_send_status(step),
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
            "resume_at": _due_of(resume) if resume.get("kind") in ("wait", "defer") else None,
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


def call_ended(tenant_id: str, *, call_id: str, variables: dict[str, Any] | None = None,
               outcome: str = "all", **kw: Any) -> list[dict[str, Any]]:
    """Panggilan selesai. `outcome` = all|request|staff (filter pemicu)."""
    return handle(
        TriggerInput(
            trigger_type="call_ended",
            tenant_id=tenant_id,
            trigger_ref=str(call_id or ""),
            variables=dict(variables or {}),
            outcome=str(outcome or "all"),
            recipient=str((variables or {}).get('nomor') or ''),
            recipient_verified=bool((variables or {}).get('nomor')),
        ),
        **kw,
    )


def call_dropped(tenant_id: str, *, call_id: str, variables: dict[str, Any] | None = None,
                 **kw: Any) -> list[dict[str, Any]]:
    """Pelanggan menutup sebelum percakapan selesai."""
    return handle(
        TriggerInput(
            trigger_type="call_dropped",
            tenant_id=tenant_id,
            trigger_ref=str(call_id or ""),
            variables=dict(variables or {}),
            recipient=str((variables or {}).get('nomor') or ''),
            recipient_verified=bool((variables or {}).get('nomor')),
        ),
        **kw,
    )


def request_event(tenant_id: str, *, kind: str, request_id: str,
                   variables: dict[str, Any] | None = None,
                   recipient: str = "", recipient_verified: bool = True,
                   request_when: datetime | None = None,
                   **kw: Any) -> list[dict[str, Any]]:
    """`request_new` | `request_confirmed` | `request_done` untuk satu permintaan."""
    if kind not in ("request_new", "request_confirmed", "request_done"):
        raise ValueError(f"pemicu permintaan tidak dikenal: {kind}")
    return handle(
        TriggerInput(
            trigger_type=kind,
            tenant_id=tenant_id,
            trigger_ref=f"{request_id}:{kind}",
            variables=dict(variables or {}),
            request_id=str(request_id or ""),
            recipient=str(recipient or ""),
            recipient_verified=bool(recipient_verified),
            request_when=request_when,
        ),
        **kw,
    )


def agent_called(tenant_id: str, *, need_id: str, variables: dict[str, Any] | None = None,
                 recipient: str = "", recipient_verified: bool = True,
                 call_id: str = "", automation_id: str = "", **kw: Any) -> list[dict[str, Any]]:
    """Pemicu "Dipanggil agen": otomasi yang dipanggil Alur agen setelah tindak lanjut."""
    return handle(
        TriggerInput(
            trigger_type="agent",
            tenant_id=tenant_id,
            trigger_ref=f"{call_id}:{need_id}" if call_id else "",
            variables=dict(variables or {}),
            need_id=str(need_id or ""),
            automation_id=automation_id,
            recipient=str(recipient or ""),
            recipient_verified=bool(recipient_verified),
        ),
        **kw,
    )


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
    moment = now or _now()
    payload = (fetcher or _default_due_fetcher)(tenant_id)
    if not isinstance(payload, dict):
        return []
    if payload.get('pending_effects'):
        from src.automation.delivery import reconcile_receipts

        reconcile_receipts(tenant_id, payload['pending_effects'], moment)
    due = payload.get("due") if isinstance(payload.get("due"), list) else []
    report = report or _default_report()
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
        context = engine_mod.Context(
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
        runner = engine_mod.AutomationEngine(
            runtime, now=moment, dry_run=False,
            tz=guards.tenant_timezone(str(item.get("timezone") or "")),
        )
        if item.get('skip_reason'):
            result = engine_mod.RunResult('skipped', skipped_reason=str(item['skip_reason']))
        elif transport is None and not version_mod.live_steps_supported(version):
            result = engine_mod.RunResult('skipped', skipped_reason='unsupported_live_step')
        elif kind == 'question':
            result = _resume_question(tenant_id, resume, runner, version, context, moment)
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
                        "status": _reported_send_status(step),
                        "reason": step.reason,
                    }
                    for step in result.steps
                    if step.type in ("message", "ask", "notify")
                ],
                "resume_at": _due_of(result.resume) or None,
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
        return engine_mod.RunResult('waiting', resume={**resume,
            'due_at': (moment + timedelta(seconds=15)).isoformat(), 'question_state': state})
    if state not in ('answered','timeout') or context.opted_out:
        return engine_mod.RunResult('skipped', skipped_reason='question_' + ('opted_out' if context.opted_out else state))
    if state == 'answered':
        context.variables['jawaban'] = progress['answer']
    else:
        context.variables.pop('jawaban', None)
        context.variables['_question_timeout'] = True
    return runner.run(version, context, resume_from=resume['step_id'], answer_lane='yes' if state == 'answered' else 'no')


def _default_due_fetcher(tenant_id: str) -> dict[str, Any] | None:
    """D-24: tidak ada antrean di container; pemanggil menyuntikkan fetcher sendiri."""
    return None


# ------------------------------------------------------- berhenti/berlanjut --


def handle_inbound_stop(
    tenant_id: str,
    text: str,
    *,
    recipient: str,
    report: ReportFn | None = None,
    snapshot: config_mod.Snapshot | None = None,
) -> dict[str, Any]:
    """Balasan pelanggan: BERHENTI/STOP dicatat, MULAI/START mencabutnya.

    Dipanggil dari jalur pesan WhatsApp masuk yang sungguhan
    (`src/inbox_wa.py` → `handle_messages`, cabang stop/job). Yang dicatat adalah
    baris `automation_optouts`, sehingga **semua** otomasi berhenti mengirim ke
    nomor itu — bukan hanya percakapan ini.
    """
    key = guards.normalize_recipient(recipient)
    if not key:
        return {"action": "answer", "reply": ""}

    # Status opt-out nomor ini menentukan arti MULAI/START — jadi dibaca dulu,
    # baru pesannya diklasifikasikan (D-C).
    snap = snapshot if snapshot is not None else config_mod.snapshot(tenant_id)
    decision = guards.classify_inbound(text, opted_out=snap.is_opted_out(key))
    if decision["action"] == "answer":
        return decision

    report = report or _default_report()
    payload: dict[str, Any] = {
        "tenant_id": tenant_id,
        "trigger_type": "inbound_stop",
        "trigger_ref": f"stop:{key}:{int(_now().timestamp())}",
        "status": "done",
        "steps": [],
        "sends": [],
    }
    if decision["action"] == "opt_out":
        payload["optout"] = key
    else:
        payload["optin"] = key

    try:
        report(payload)
    except Exception:  # noqa: BLE001 — pencatatan tidak boleh menggagalkan balasan
        pass
    # Perubahan status harus berlaku seketika, bukan setelah TTL snapshot habis.
    config_mod.clear(tenant_id)
    return decision


def enabled() -> bool:
    """Saklar operator: otomasi hanya berjalan bila tidak dimatikan lewat env."""
    return guards.global_enabled() and os.environ.get("AUTOMATION_SCHEDULER", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )
