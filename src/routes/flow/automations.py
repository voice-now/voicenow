"""Flow routes — /api/automations* (list, create, activate, dry-run).

Imported by :mod:`src.unified_server_flow_routes`; see the package docstring of
:mod:`src.routes.flow` for the split layout.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Request

import src.unified_server_flow_routes as _facade  # late-bound patch seam
from src.flow import schema as flow_schema

from src.routes.flow.common import (
    _AUTOMATION_COLS,
    _delete,
    _tenant_context,
    _tid,
    _webhook_configured,
    router,
)
from src.routes.flow.schemas import AutomationCreate, AutomationPatch, DryRunRequest
from src.routes.flow.views import _automation_view


# --------------------------------------------------------------- otomasi ---


@router.get("/automations")
def list_automations(request: Request) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _facade._automations(tenant_id)
    if not rows and _facade._select("automations", {"select": "id", "tenant_id": f"eq.{tenant_id}",
                                            "limit": "1"}) is None:
        raise HTTPException(status_code=503, detail="automation could not be read — reload the page")
    counts = _facade._run_counts(tenant_id)
    return {
        "items": [_automation_view(row, counts) for row in rows],
        "categories": flow_schema.CATALOG["wfCats"] if "wfCats" in flow_schema.CATALOG else [],
    }


@router.get("/automations/templates")
def list_templates() -> dict[str, Any]:
    from src.automation import version as automation_version

    return {
        "items": [
            {
                "id": tpl["id"], "cat": tpl["cat"], "name": tpl["name"],
                "desc": tpl["desc"], "benefit": tpl["benefit"],
                "trigger": tpl["trigger"],
                "audience": automation_version.audience_of(tpl["steps"]),
                "how_it_works": automation_version.how_it_works(
                    automation_version.normalize_version(tpl)
                ),
            }
            for tpl in automation_version.WF_TEMPLATES
        ],
        "categories": flow_schema.CATALOG["wfCats"],
        "triggers": flow_schema.CATALOG["triggers"],
        "stepTypes": flow_schema.CATALOG["stepTypes"],
        "stepDefaults": flow_schema.CATALOG["stepDefaults"],
        "lanes": flow_schema.CATALOG["lanes"],
        "vars": flow_schema.CATALOG["vars"],
        "answerTypes": flow_schema.CATALOG["answerTypes"],
        "ops": flow_schema.CATALOG["ops"],
        "updateStatuses": flow_schema.CATALOG["updateStatuses"],
        "waitUnits": flow_schema.CATALOG["waitUnits"],
    }


@router.post("/automations")
def create_automation(request: Request, body: AutomationCreate) -> dict[str, Any]:
    from src.automation import version as automation_version

    tenant_id = _tid(request)
    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    version = (automation_version.from_template(body.template_id)
               if body.template_id else automation_version.blank())
    audience = automation_version.audience_of(version["steps"])
    status = body.status if body.status in ("draft", "active", "off") else "draft"
    if not automation_version.require_draft_first(audience, status, None):
        raise HTTPException(status_code=409, detail="otomasi ke pelanggan selalu mulai sebagai draf")
    created = _facade._insert("automations", {
        "tenant_id": tenant_id,
        "template_id": body.template_id or None,
        "status": "draft",
        "live": version,
        "draft": version,
        "audience": audience,
    })
    if created is None:
        raise HTTPException(status_code=502, detail="could not create the automation")
    return _automation_view(created, {})


@router.get("/automations/{automation_id}")
def get_automation(request: Request, automation_id: str) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _facade._select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    row = rows[0]
    ctx = _tenant_context(_facade._tenant_row(tenant_id) or {})
    from src.automation import version as automation_version

    draft = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    if any(s.get('type') == 'webhook' for s in automation_version.walk(draft.get('steps') or [])):
        ctx['webhook_ready'] = _webhook_configured(tenant_id)
    others = [{"id": a.get("id"), "name": (a.get("live") or a.get("draft") or {}).get("name", ""),
               "status": a.get("status")} for a in _facade._automations(tenant_id) if a.get("id") != automation_id]
    counts = _facade._run_counts(tenant_id)
    recent = _facade._select('automation_runs', {'select':'skipped_reason,status', 'tenant_id':f'eq.{tenant_id}',
                      'automation_id':f'eq.{automation_id}', 'order':'started_at.desc', 'limit':'1'}) if counts.get(automation_id) else []
    last = (recent or [{}])[0]
    channel_hold = last.get('skipped_reason') if last.get('status') == 'skipped' else None
    return {
        **_automation_view(row, counts),
        'last_channel_hold': channel_hold if channel_hold in ('channel_transition','official_customer_workflow_not_enabled') else None,
        'recent_effects': _facade._select('automation_effects', {
            'select': 'kind,status,created_at', 'tenant_id': f'eq.{tenant_id}', 'automation_id': f'eq.{automation_id}',
            'order': 'created_at.desc', 'limit': '5'}),
        "issues": automation_version.issues(
            {k: v for k, v in draft.items() if k in ("name", "trigger", "steps")},
            tenant=ctx, automations=others, self_id=automation_id,
        ),
        "requirements": automation_version.requirements(draft, ctx),
        "how_it_works": automation_version.how_it_works(draft, tenant=ctx, automations=others),
    }


@router.patch("/automations/{automation_id}")
def patch_automation(request: Request, automation_id: str, body: AutomationPatch) -> dict[str, Any]:
    from src.automation import version as automation_version

    tenant_id = _tid(request)
    rows = _facade._select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    payload: dict[str, Any] = {}
    if body.version is not None:
        version = automation_version.normalize_version(body.version)
        errors = flow_schema.validate_automation(version)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
        payload["draft"] = version
        payload["audience"] = automation_version.audience_of(version["steps"])
    if body.status is not None:
        if body.status not in ("draft", "active", "off"):
            raise HTTPException(status_code=422, detail="unknown status")
        if body.status == "active":
            raise HTTPException(status_code=409, detail="gunakan Aktifkan supaya pemeriksaan server berjalan")
        payload["status"] = body.status
    if not payload:
        raise HTTPException(status_code=422, detail="no changes")
    updated = _facade._update("automations", automation_id, payload)
    if updated is None:
        raise HTTPException(status_code=502, detail="could not save the automation")
    return _automation_view(updated, _facade._run_counts(tenant_id))


@router.post("/automations/{automation_id}/activate")
def activate_automation(request: Request, automation_id: str) -> dict[str, Any]:
    from src.automation import version as automation_version

    tenant_id = _tid(request)
    rows = _facade._select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    row = rows[0]
    draft = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    ctx = _tenant_context(_facade._tenant_row(tenant_id) or {})
    if any(s.get('type') == 'webhook' for s in automation_version.walk(draft.get('steps') or [])):
        ctx['webhook_ready'] = _webhook_configured(tenant_id)
    others = [{"id": a.get("id"), "name": (a.get("live") or a.get("draft") or {}).get("name", ""),
               "status": a.get("status")} for a in _facade._automations(tenant_id) if a.get("id") != automation_id]
    try:
        automation_version.assert_activatable(
            {k: v for k, v in draft.items() if k in ("name", "trigger", "steps")},
            tenant=ctx, automations=others, self_id=automation_id,
        )
    except automation_version.AutomationError as exc:
        raise HTTPException(status_code=409, detail={
            "message": "otomasi belum bisa diaktifkan",
            "errors": exc.errors,
            "issues": exc.issues_map,
        })
    updated = _facade._update("automations", automation_id, {
        "live": draft,
        "status": "active",
        "audience": automation_version.audience_of(draft.get("steps") or []),
        "activated_at": datetime.now(timezone.utc).isoformat(),
    })
    if updated is None:
        raise HTTPException(status_code=502, detail="could not enable the automation")
    return _automation_view(updated, _facade._run_counts(tenant_id))


@router.post("/automations/{automation_id}/off")
def deactivate_automation(request: Request, automation_id: str) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _facade._select("automations", {"select": "id", "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    updated = _facade._update("automations", automation_id, {"status": "off"})
    if updated is None:
        raise HTTPException(status_code=502, detail="could not disable the automation")
    return _automation_view(updated, _facade._run_counts(tenant_id))


@router.delete("/automations/{automation_id}")
def delete_automation(request: Request, automation_id: str) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _facade._select("automations", {"select": "id", "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    if not _delete("automations", automation_id):
        raise HTTPException(status_code=502, detail="could not delete the automation")
    return {"deleted": automation_id}


@router.post("/automations/{automation_id}/dry-run")
def dry_run_automation(request: Request, automation_id: str, body: DryRunRequest) -> dict[str, Any]:
    """Uji interaktif: tidak pernah memanggil pengirim, webhook, atau email."""
    from src.automation import engine as automation_engine

    tenant_id = _tid(request)
    rows = _facade._select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    row = rows[0]
    version = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    ctx = _tenant_context(_facade._tenant_row(tenant_id) or {})
    now = datetime.now(timezone.utc)
    variables = _sample_variables(body.sample, ctx)
    context = automation_engine.Context(
        variables=variables,
        recipient=str(body.sample.get("nomor") or "628000000000"),
        hours_open=_hours_open(_facade._tenant_row(tenant_id) or {}),
    )
    result, transport = automation_engine.dry_run(
        version, now=now, context=context, answers=body.answers,
        automations=_facade._automations(tenant_id),
    )
    return {
        "result": result.as_dict(),
        "would_send": transport.calls,
        "note": "Uji tidak mengirim apa pun. Nomor dan nama di bawah adalah contoh.",
    }


def _sample_variables(sample: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    return {
        "bisnis": ctx.get("name") or "Bisnis Anda",
        "jam_buka": "10:00",
        "nama": sample.get("nama") or "Rina",
        "nomor": sample.get("nomor") or "0812-0000-0001",
        "ringkasan": sample.get("ringkasan") or "Reservasi empat orang besok malam",
        "durasi": sample.get("durasi") or "2 menit",
        "hasil": sample.get("hasil") or "Permintaan dicatat",
        "kebutuhan": sample.get("kebutuhan") or "Reservasi meja, 4 orang, besok 19:00",
        "tanggal": sample.get("tanggal") or "besok",
        "jam": sample.get("jam") or "19:00",
        "jumlah": sample.get("jumlah") or "4",
        "status": sample.get("status") or "Perlu keputusan",
        "tautan": sample.get("tautan") or "voicenow.id/p/contoh",
    }


def _hours_open(row: dict[str, Any]) -> bool | None:
    """Status jam layanan sekarang untuk langkah `hours`; None bila belum diisi."""
    published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    kb = published.get("kb_basic") if isinstance(published.get("kb_basic"), dict) else {}
    text = str(kb.get("business_hours") or "").strip()
    if not text:
        return None
    try:
        from src.prompts.hours import evaluate_now

        return evaluate_now(text) != "closed"
    except Exception:
        return None
