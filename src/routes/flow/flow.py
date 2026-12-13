"""Flow routes — /api/agents/me/flow* and /api/onboarding/template.

Imported by :mod:`src.unified_server_flow_routes`; see the package docstring of
:mod:`src.routes.flow` for the split layout.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

import src.unified_server_flow_routes as _facade  # late-bound patch seam
from src.flow import render as flow_render
from src.flow import schema as flow_schema
from src.flow import trace as flow_trace
from src.flow.graph.error_paths import graph_error_paths
from src.flow.graph.migrate import MigrationError, MigrationResult, migrate_document
from src.flow.graph.validate import validate_graph
from src.inbox_text import number_digits

from src.routes.flow.common import _headers, _rest, _tenant_context, _tid, router
from src.routes.flow.schemas import (
    ApplyTemplateRequest,
    FlowMigrate,
    FlowPatch,
    FlowPreview,
    FlowTest,
    OnboardingTemplateRequest,
)
from src.routes.flow.views import _draft_flow, _flow_checks, _published_flow


# ------------------------------------------------------------------- alur ---


@router.get("/agents/me/flow")
def get_flow(request: Request, format: str | None = None) -> dict[str, Any]:
    tenant_id = _tid(request)
    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    if format not in (None, "", "graph"):
        raise HTTPException(status_code=422, detail="format must be 'graph' when given")
    if format == "graph":
        return _graph_view(row)
    ctx = _tenant_context(row)
    draft, draft_migrated = _draft_flow(row)
    published, published_migrated = _published_flow(row)
    automations = _facade._automations(tenant_id)
    return {
        "tenant_id": tenant_id,
        "draft": draft,
        "published": published,
        "draft_migrated": draft_migrated,
        "published_migrated": published_migrated,
        "dirty": draft != published,
        "checks": _flow_checks(draft, ctx, automations),
        "context": ctx,
        # Kebutuhan yang dipasang tiap template untuk jenis bisnis tenant ini: dihitung
        # server supaya layar onboarding tidak menyalin aturan pemasangan.
        "template_libs": {
            entry["id"]: [flow_schema.CATALOG["needLibrary"][lib]["name"]
                          for lib in flow_schema.template_libs(entry["id"], ctx.get("vertical") or "")
                          if lib in flow_schema.CATALOG["needLibrary"]]
            for entry in flow_schema.CATALOG["agentTemplates"]
        },
        "catalog": {
            "fieldTypes": flow_schema.CATALOG["fieldTypes"],
            "actions": flow_schema.CATALOG["actions"],
            "needLibrary": flow_schema.CATALOG["needLibrary"],
            "agentTemplates": flow_schema.CATALOG["agentTemplates"],
            "rules": flow_schema.CATALOG["rules"],
            "verticals": flow_schema.CATALOG["verticals"],
        },
    }


@router.patch("/agents/me/flow")
def patch_flow(request: Request, body: FlowPatch) -> Any:
    tenant_id = _tid(request)
    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    if body.flow_graph is not None:
        if body.flow is not None:
            raise HTTPException(status_code=422, detail="send flow or flow_graph, not both")
        return _save_flow_graph(tenant_id, row, body.flow_graph)
    if body.flow is None:
        raise HTTPException(status_code=422, detail="send flow or flow_graph")
    flow, coerce_errors = flow_schema.coerce_flow(body.flow)
    errors = coerce_errors + flow_schema.validate_flow(flow)
    if errors:
        raise HTTPException(status_code=422, detail={"errors": errors})
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    updated = {**draft, "flow": flow}
    if not _facade._patch_tenant(tenant_id, {"agent_config_draft": updated}):
        raise HTTPException(status_code=502, detail="could not save the flow draft")
    ctx = _tenant_context(row)
    published, _ = _published_flow(row)
    return {
        "draft": flow,
        "published": published,
        "dirty": flow != published,
        "checks": _flow_checks(flow, ctx, _facade._automations(tenant_id)),
    }


# ----------------------------------------------------------------- graf v2 ---
#
# The graph form editor saves the version-2 document where the engine reads it
# (``agent_config.flow_graph``), validates with the same server validator the
# compiler calls, and previews a step-list tenant's migration before writing.
# The step-list body above is untouched: the engine still serves it while a
# tenant has no graph, so an old client cannot break a migrated tenant.


_GRAPH_KEYS = ("flow_graph", "graph")


def _config(row: dict[str, Any], key: str) -> dict[str, Any]:
    value = row.get(key)
    return value if isinstance(value, dict) else {}


def _stored_graph(row: dict[str, Any]) -> dict[str, Any] | None:
    """The version-2 document the engine would read, published first."""
    for config_key in ("agent_config", "agent_config_draft"):
        config = _config(row, config_key)
        for graph_key in _GRAPH_KEYS:
            candidate = config.get(graph_key)
            if isinstance(candidate, dict) and candidate.get("version") == 2:
                return candidate
    return None


def _convert_flow(flow: dict[str, Any]) -> tuple[MigrationResult | None, list[str]]:
    """Run the migration module in memory; ``None`` means the source cannot convert."""
    try:
        return migrate_document(flow, "agent"), []
    except MigrationError as exc:
        return None, list(exc.errors)


def _migration_preview(flow: dict[str, Any]) -> dict[str, Any]:
    result, warnings = _convert_flow(flow)
    if result is None:
        return {"source": "steps", "graph": None, "warnings": warnings,
                "needs_human_decision": []}
    return {
        "source": "steps",
        "graph": result.document,
        "warnings": warnings + validate_graph(result.document),
        "needs_human_decision": result.decisions,
    }


def _edit_flow(row: dict[str, Any]) -> dict[str, Any]:
    """The flow the editor works on: the draft when it stores one.

    ``flow_from_tenant`` synthesizes a blank flow when the config has no
    ``flow`` key. A tenant whose draft only carries a greeting still has its
    real (published) flow, and previewing the migration of that blank stand-in
    would describe a different conversation than the engine runs.
    """
    draft = _config(row, "agent_config_draft")
    if isinstance(draft.get("flow"), dict):
        return _draft_flow(row)[0]
    return _published_flow(row)[0]


def _graph_view(row: dict[str, Any]) -> dict[str, Any]:
    """``?format=graph``: the stored graph, or a dry-run of the old flow."""
    graph = _stored_graph(row)
    if graph is not None:
        return {"source": "graph", "graph": graph, "warnings": [],
                "needs_human_decision": []}
    return _migration_preview(_edit_flow(row))


def _save_flow_graph(tenant_id: str, row: dict[str, Any], graph: dict[str, Any]) -> Any:
    """Validate, then store the graph in the column the engine reads."""
    errors = graph_error_paths(graph, validate_graph(graph))
    if errors:
        return JSONResponse(status_code=400, content={"errors": errors})
    config = _config(row, "agent_config")
    if not _facade._patch_tenant(tenant_id, {"agent_config": {**config, "flow_graph": graph}}):
        raise HTTPException(status_code=502, detail="could not save the graph")
    return graph


@router.post("/agents/me/flow/migrate")
def migrate_flow(request: Request, body: FlowMigrate) -> Any:
    """Dry-run (default) or apply the step-list -> graph conversion.

    Apply never overwrites an existing version-2 document: a second click, or a
    race with another tab, returns the document that is already stored. The
    replaced configuration is kept under ``flow_graph_backup`` with the instant
    of the migration, so a tenant can see exactly what changed.
    """
    tenant_id = _tid(request)
    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    existing = _stored_graph(row)
    if existing is not None:
        return {"applied": False, "source": "graph", "graph": existing,
                "warnings": [], "needs_human_decision": []}
    result, warnings = _convert_flow(_edit_flow(row))
    if result is None:
        raise HTTPException(status_code=422, detail={
            "errors": [{"path": "flow", "message": message} for message in warnings],
        })
    warnings = warnings + validate_graph(result.document)
    if not body.apply:
        return {"applied": False, "source": "steps", "graph": result.document,
                "warnings": warnings, "needs_human_decision": result.decisions}
    if warnings:
        return JSONResponse(status_code=422, content={
            "errors": graph_error_paths(result.document, warnings),
        })
    config = _config(row, "agent_config")
    backup = {
        "at": datetime.now(timezone.utc).isoformat(),
        "flow": config.get("flow"),
        "flow_graph": config.get("flow_graph"),
    }
    saved = {**config, "flow_graph": result.document, "flow_graph_backup": backup}
    if not _facade._patch_tenant(tenant_id, {"agent_config": saved}):
        raise HTTPException(status_code=502, detail="could not save the migrated graph")
    return {"applied": True, "source": "graph", "graph": result.document,
            "warnings": [], "needs_human_decision": result.decisions}


def _install_agent_template(params: dict[str, Any]) -> dict[str, Any] | None:
    """None only means the additive migration is missing. A timeout is ambiguous."""
    try:
        response = httpx.post(_rest("rpc/apply_agent_template_draft"), headers=_headers(),
                              json=params, timeout=12)
    except httpx.RequestError as exc:
        raise HTTPException(503, "The install result is not known yet. Try again to check it.") from exc
    if response.status_code == 404 and response.json().get("code") == "PGRST202":
        return None
    if response.status_code == 400 and response.json().get("code") == "22023":
        raise HTTPException(409, "The template selection changed. Reopen your selection.")
    if not response.is_success:
        raise HTTPException(503, "The template could not be checked yet. Try again.")
    return response.json()


def _save_flow_without_presets(tenant_id: str, row: dict, flow: dict, phone: str) -> None:
    # Older DBs can save the draft during a rolling migration, but must not
    # install automations without the atomic ownership key. Compare-and-swap.
    draft = row.get("agent_config_draft") or {}
    merged = {**draft, "flow": flow}
    if phone:
        merged["admin_phone"] = phone
    response = httpx.patch(_rest("tenants"), params={
        "id": f"eq.{tenant_id}", "agent_config_draft": "eq." + json.dumps(draft, separators=(",", ":")),
        "select": "id",
    }, headers={**_headers(), "Prefer": "return=representation"}, json={"agent_config_draft": merged},
        timeout=10)
    if not response.is_success or not response.json():
        raise HTTPException(409, "The draft changed or is not saved. Reload before trying again.")


@router.post("/agents/me/flow/apply-template")
def apply_template(request: Request, body: ApplyTemplateRequest) -> dict[str, Any]:
    return _apply_template(_tid(request), body)


@router.post("/onboarding/template")
def apply_onboarding_template(request: Request, body: OnboardingTemplateRequest) -> dict[str, Any]:
    """Save the template and its team contact together for the business shown in setup."""
    tenant_id = _tid(request)
    # Accept a local Indonesian number, 62…, or an explicit international prefix.
    # The shared number parser handles common visual separators and length limits.
    raw = body.admin_phone.strip(" ")
    compact = re.sub(r"[ ().-]", "", raw)
    digits = number_digits(raw)
    if (not digits or not re.fullmatch(r"(?:\+[1-9]|62[1-9]|0[1-9])[0-9]+", compact)
            or (digits.startswith("62") and not re.fullmatch(r"62[1-9][0-9]{7,12}", digits))):
        raise HTTPException(422, "invalid_notification_phone")
    return _apply_template(tenant_id, ApplyTemplateRequest(
        template=body.template, request_id=body.request_id, admin_phone="+" + digits,
    ), require_atomic_install=True)


def _apply_template(tenant_id: str, body: ApplyTemplateRequest, *, require_atomic_install: bool = False) -> dict[str, Any]:
    """Apply the chosen flow and reconcile its managed presets in one transaction."""
    from src.automation import version as automation_version

    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(503, "The tenant could not be read. Reload the page.")
    if body.template not in flow_schema.TEMPLATES:
        raise HTTPException(422, detail={"errors": [f"template {body.template!r} tidak dikenal"]})
    if body.replace_existing and body.request_id is None:
        raise HTTPException(422, "Pemasangan ulang memerlukan identitas permintaan.")
    ctx = _tenant_context(row)
    vertical = body.vertical or str(ctx.get("vertical") or "")
    base = flow_schema.build_flow(body.template, vertical)
    presets = []
    for template_id in flow_schema.template_automations(body.template, vertical, base):
        version = automation_version.from_template(template_id)
        audience = automation_version.audience_of(version["steps"])
        activate = False
        if audience == "team":
            try:
                automation_version.assert_activatable(version, tenant=ctx, automations=[])
                activate = True
            except automation_version.AutomationError:
                pass
        presets.append({"template_id": template_id, "version": version,
                        "audience": audience, "activate": activate})
    phone = body.admin_phone.strip()
    result = _facade._install_agent_template({
        "p_tenant": tenant_id, "p_request": str(body.request_id or uuid4()),
        "p_template": body.template, "p_vertical": vertical, "p_flow": base, "p_presets": presets,
        "p_links": {lib: flow_schema.automation_lib(lib) for lib in flow_schema.CATALOG["needLibrary"]},
        "p_phone": phone, "p_replace": body.replace_existing,
    })
    if result is None:
        # Only the RPC records request IDs. A replay through the legacy fallback
        # could overwrite a newer contact saved by the owner in another tab.
        if require_atomic_install:
            raise HTTPException(503, "onboarding_template_store_unavailable")
        # Preserve existing choices when the migration is temporarily unavailable.
        existing = (row.get("agent_config_draft") or {}).get("flow") or {}
        if body.replace_existing and existing:
            raise HTTPException(503, "Reinstall is not available yet. Your draft is still saved.")
        flow = existing if existing.get("template") == body.template else base
        _facade._save_flow_without_presets(tenant_id, row, flow, phone)
        result = {"draft": flow, "automations_installed": [], "notes": [
            "Alur tersimpan. Otomasi belum terpasang. Coba pasang lagi setelah layanan tersedia."
        ]}
    return {**result, "checks": _flow_checks(result["draft"], ctx, _facade._automations(tenant_id))}


@router.post("/agents/me/flow/preview")
def preview_flow(request: Request, body: FlowPreview) -> dict[str, Any]:
    """Instruksi hasil renderer backend untuk satu alur (draf yang sedang disunting)."""
    tenant_id = _tid(request)
    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    if body.flow is None:
        flow, _ = _draft_flow(row)
    else:
        flow, coerce_errors = flow_schema.coerce_flow(body.flow)
        errors = coerce_errors + flow_schema.validate_flow(flow)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
    ctx = _tenant_context(row)
    draft_cfg = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    published_cfg = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    # Data bisnis tidak ikut berubah saat alur disunting, jadi konteks draf dibaca
    # dari gabungan: draf menang, terbit jadi cadangan (jam layanan ada di sana).
    agent = {**published_cfg, **draft_cfg}
    kb = agent.get("kb_basic") if isinstance(agent.get("kb_basic"), dict) else {}
    automations = [
        {"id": a.get("id"), "name": (a.get("live") or a.get("draft") or {}).get("name", ""),
         "status": a.get("status")}
        for a in _facade._automations(tenant_id)
    ]
    text = flow_render.render_instructions(
        flow,
        tenant={"name": row.get("name"), "greeting": agent.get("greeting"),
                "hours": _hours_from_kb(kb), "services": _services_from_kb(kb),
                "zone": str(kb.get("timezone") or ""), "docs": agent.get("docs") or []},
        persona_name=str(agent.get("persona_name") or "agen"),
        vertical_label=_vertical_label(ctx.get("vertical"), str(agent.get("language") or "en")),
        automations=automations,
        locale=str(agent.get("language") or "en"),
    )
    return {"instructions": text, "flow": flow}


@router.post("/agents/me/flow/uji")
def test_flow(request: Request, body: FlowTest) -> dict[str, Any]:
    """Jejak keputusan Uji agen dari kode runtime (F8).

    Memakai alur DRAF supaya pemilik bisa menguji sebelum menerbitkan, dan
    memakai modul keputusan yang sama dengan panggilan hidup. Bukan panggilan
    suara dan tidak memanggil model — `evidence` menyatakan itu di layar.
    """
    tenant_id = _tid(request)
    row = _facade._tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    if body.flow is None:
        flow, _ = _draft_flow(row)
    else:
        flow, coerce_errors = flow_schema.coerce_flow(body.flow)
        errors = coerce_errors + flow_schema.validate_flow(flow)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})
    if not isinstance(flow, dict) or not (flow.get("needs") or []):
        raise HTTPException(status_code=409, detail="this flow has no requirement to test yet")
    utterances = [t for t in (body.utterances or []) if str(t).strip()][:40]

    ctx = _tenant_context(row)
    draft_cfg = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    published_cfg = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    agent = {**published_cfg, **draft_cfg}
    outcome = flow_trace.replay(
        flow, utterances, locale=str(agent.get("language") or "en")
    )
    persona = str(agent.get("persona_name") or "agen")
    payload = outcome.as_dict()
    # The engine selector is read once per conversation entry point. The graph
    # result is additive here: the UI keeps the legacy trace it already renders,
    # and the stored graph (when the flow has been migrated) is shown next to it.
    from src.flow.graph.session import engine_for, turn_reply

    engine, graph_doc = engine_for(agent)
    payload["engine"] = engine
    if graph_doc is not None:
        try:
            # Uji agen is a draft rehearsal, not a live conversation: the
            # tenant comes from the verified session and the conversation id is
            # that tenant's draft thread. No checkpointer is passed, so the
            # rehearsal writes no checkpoint and cannot resume a real thread.
            payload["graph"] = turn_reply(
                graph_doc,
                [{"role": "user", "content": utterance} for utterance in utterances],
                tenant_id=tenant_id,
                conversation_id=f"flow-draft:{tenant_id}",
            )
        except Exception as exc:  # a broken stored graph must not break Uji agen
            payload["graph"] = {"error": type(exc).__name__}
    payload.update({
        "greeting": flow_trace.greeting_for(
            flow,
            {"name": row.get("name"), "greeting": agent.get("greeting"),
             "language": agent.get("language")},
            persona,
        ),
        "vertical_label": _vertical_label(
            ctx.get("vertical"), str(agent.get("language") or "en")
        ),
        "evidence": flow_trace.check_supported(),
        "draft": True,
    })
    return payload


@router.get("/agents/me/flow/catalog")
def get_catalog() -> dict[str, Any]:
    """Katalog pilihan untuk UI (satu sumber: shared/flow-catalog.json)."""
    return flow_schema.CATALOG


def _hours_from_kb(kb: dict[str, Any]) -> dict[str, Any] | None:
    text = str(kb.get("business_hours") or "").strip()
    if not text:
        return None
    import re as _re

    match = _re.search(r"(\d{1,2}[:.]\d{2})\s*(?:-|sampai|s/d|to)\s*(\d{1,2}[:.]\d{2})", text)
    if not match:
        return {"mode": "custom", "label": text}
    open_ = match.group(1).replace(".", ":")
    close = match.group(2).replace(".", ":")
    return {"mode": "range", "open": open_, "close": close, "label": text}


def _services_from_kb(kb: dict[str, Any]) -> list[str]:
    raw = kb.get("services")
    if isinstance(raw, list):
        return [str(x) for x in raw if str(x).strip()]
    if isinstance(raw, str):
        return [part.strip() for part in raw.split(",") if part.strip()]
    return []


def _vertical_label(vertical: str | None, locale: str = "en") -> str:
    from src.prompts.locales import normalize_locale

    key = "label_en" if normalize_locale(locale) == "en" else "label"
    for entry in flow_schema.CATALOG["verticals"]:
        if entry["id"] == vertical:
            return str(entry.get(key) or entry["label"]).lower()
    return "business" if normalize_locale(locale) == "en" else "bisnis"
