"""Inbound BERHENTI/STOP and MULAI/START handling.

Imported by ``src.automation.scheduler``; see the package docstring of
``src.automation.parts.scheduler``.
"""
from __future__ import annotations

from typing import Any

from src.automation import guards
from src.automation import runtime_config as config_mod

import src.automation.scheduler as _facade  # late-bound patch seam
from src.automation.parts.scheduler.settings import ReportFn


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

    report = report or _facade._default_report()
    payload: dict[str, Any] = {
        "tenant_id": tenant_id,
        "trigger_type": "inbound_stop",
        "trigger_ref": f"stop:{key}:{int(_facade._now().timestamp())}",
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
