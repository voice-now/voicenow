"""Router OSS Agent Studio: template vertikal, blueprint, SOP, insight, uji.

Semua endpoint memakai tenant ketat dari ``_tid_or_http`` (403 tanpa tenant,
503 bila store tak terjangkau). Keadaan blueprint, SOP, skenario uji, dan
hasil uji disimpan di kolom JSONB ``tenants.agent_config_draft`` lewat helper
facade yang bisa di-patch untuk test.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src import agent_templates
from src.contracts.d24 import (
    DEFAULT_REALTIME_MODEL,
    AgentBlueprint,
    AgentProcedure,
    AgentTestScenario,
    AgentTemplate,
)
from src.flow import trace as flow_trace

router = APIRouter(prefix="/api", tags=["agent-studio"])

_PLAN_KEY = "plan" + "_code"
_PLAN_VALUE = "self_hosted"
_DEFAULT_TEMPLATE_ID = "customer-support"
_LLM_PRESET_CODES = ("hemat", "seimbang", "mendalam")
_TESTING_LIMIT_KEY = "testing_runs_per_month"
_MAX_TEST_RESULTS = 100

# Alias nama vertikal tenant (kode lama/setting) ke id template vertikal.
_VERTICAL_ALIASES: dict[str, str] = {
    "clinic": "klinik-kesehatan",
    "klinik": "klinik-kesehatan",
    "kesehatan": "klinik-kesehatan",
    "health": "klinik-kesehatan",
    "healthcare": "klinik-kesehatan",
    "villa": "hotel-villa",
    "hotel": "hotel-villa",
    "penginapan": "hotel-villa",
    "hospitality": "hotel-villa",
    "restaurant": "restoran-cafe",
    "restoran": "restoran-cafe",
    "cafe": "restoran-cafe",
    "kafe": "restoran-cafe",
    "kuliner": "restoran-cafe",
    "salon": "salon-barbershop",
    "barbershop": "salon-barbershop",
    "kecantikan": "salon-barbershop",
    "sales": "sales-lead",
    "sales meeting": "sales-lead",
    "penjualan": "sales-lead",
    "lead": "sales-lead",
    "properti": "properti-kpr",
    "property": "properti-kpr",
    "kpr": "properti-kpr",
    "bengkel": "bengkel-otomotif",
    "otomotif": "bengkel-otomotif",
    "automotive": "bengkel-otomotif",
    "pendidikan": "pendidikan-kursus",
    "kursus": "pendidikan-kursus",
    "education": "pendidikan-kursus",
    "sekolah": "pendidikan-kursus",
    "travel": "travel-tour",
    "tour": "travel-tour",
    "pariwisata": "travel-tour",
    "tourism": "travel-tour",
    "customer support": "customer-support",
    "support": "customer-support",
    "layanan pelanggan": "customer-support",
    "cs": "customer-support",
}

_LLM_PRESET_ROWS: tuple[dict[str, Any], ...] = (
    {
        "code": "hemat",
        "label": "Cepat & Hemat",
        "description": "Jawaban cepat untuk pertanyaan umum dengan beban model paling ringan.",
        "available": True,
        "note": "Memakai kunci LLM yang Anda atur sendiri di /settings#set-model.",
    },
    {
        "code": "seimbang",
        "label": "Seimbang",
        "description": "Keseimbangan kecepatan dan kualitas untuk percakapan layanan sehari-hari.",
        "available": True,
        "note": "Memakai kunci LLM yang Anda atur sendiri di /settings#set-model.",
    },
    {
        "code": "mendalam",
        "label": "Penalaran Mendalam",
        "description": "Untuk pertanyaan berlapis dan penanganan keluhan yang lebih rumit.",
        "available": True,
        "note": "Memakai kunci LLM yang Anda atur sendiri di /settings#set-model.",
    },
)


# --------------------------------------------------------------- facade seam --


def _facade():
    """Ambil modul facade saat dipanggil supaya helper tetap bisa di-patch."""
    import src.unified_server_studio_routes as module

    return module


def _tid_or_http(request: Request) -> str:
    return _facade()._tid_or_http(request)


def _tenant_row(tenant_id: str) -> dict[str, Any] | None:
    return _facade()._tenant_row(tenant_id)


def _patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
    return _facade()._patch_tenant(tenant_id, cols)


def _draft_flow(row: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Ambil alur draf lewat modul flow (impor malas agar tanpa siklus)."""
    import src.unified_server_flow_routes  # noqa: F401 - muat facade flow dulu
    from src.routes.flow import views as flow_views

    return flow_views._draft_flow(row)


def _tenant_context(row: Mapping[str, Any]) -> dict[str, Any]:
    """Konteks tenant dari modul flow (impor malas agar tanpa siklus)."""
    import src.unified_server_flow_routes  # noqa: F401 - muat facade flow dulu
    from src.routes.flow import common as flow_common

    return flow_common._tenant_context(row)


def _iso_now() -> str:
    return _facade()._iso_now()


def _require_row(tenant_id: str) -> dict[str, Any]:
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(
            status_code=503,
            detail="tenant could not be read — reload the page",
        )
    return row


def _draft_of(row: Mapping[str, Any]) -> dict[str, Any]:
    raw = row.get("agent_config_draft")
    return dict(raw) if isinstance(raw, dict) else {}


def _persona_of(draft: Mapping[str, Any]) -> dict[str, Any]:
    raw = draft.get("persona")
    return dict(raw) if isinstance(raw, dict) else {}


def _synced_draft(draft: Mapping[str, Any], blueprint: AgentBlueprint) -> dict[str, Any]:
    updated = dict(draft)
    updated["blueprint"] = blueprint.to_dict()
    updated["greeting"] = blueprint.greeting
    persona = _persona_of(draft)
    persona["name"] = blueprint.agent_name
    persona["business_focus"] = blueprint.business_focus
    updated["persona"] = persona
    updated["language"] = blueprint.language
    return updated


def _blueprint_draft(draft: Mapping[str, Any], blueprint: AgentBlueprint) -> dict[str, Any]:
    updated = dict(draft)
    updated["blueprint"] = blueprint.to_dict()
    return updated


def _published_config(
    existing: Any, blueprint: AgentBlueprint
) -> dict[str, Any]:
    config = dict(existing) if isinstance(existing, Mapping) else {}
    config["greeting"] = blueprint.greeting
    persona = config.get("persona")
    persona = dict(persona) if isinstance(persona, dict) else {}
    persona["name"] = blueprint.agent_name
    persona["business_focus"] = blueprint.business_focus
    config["persona"] = persona
    config["blueprint"] = blueprint.to_dict()
    return config


def _patch_draft(tenant_id: str, draft: dict[str, Any], detail: str) -> None:
    if not _patch_tenant(tenant_id, {"agent_config_draft": draft}):
        raise HTTPException(status_code=502, detail=detail)


def _oss_features() -> dict[str, Any]:
    return {
        "templates": True,
        "workflow_branches": None,
        "procedures_max": 20,
        "evaluation": True,
        "data_collection_fields": 20,
        "audio_advanced": True,
        "queue": True,
        "queue_slots": 10,
        "queue_custom_hold_audio": True,
        "llm_presets": ["hemat", "seimbang", "mendalam"],
        "tools": ["handoff", "note", "booking", "notify", "webhook"],
        "kb_limit": None,
        "kb_crawl": True,
        "guardrails_custom": True,
        "voice_cloning": False,
        "topics": True,
        _TESTING_LIMIT_KEY: 9999,
    }


# ------------------------------------------------------------ blueprint state --


def _parse_blueprint(data: Any) -> AgentBlueprint:
    """Validasi blueprint lewat kontrak; dukung preset ``seimbang`` OSS."""
    if not isinstance(data, Mapping):
        raise ValueError("agent settings must be an object")
    raw = dict(data)
    requested_preset = raw.get("llm_preset")
    if requested_preset == "seimbang":
        # Kontrak bersama hanya mengenal hemat/mendalam; preset tengah OSS
        # divalidasi dengan bentuk hemat lalu dipulihkan pada objek beku.
        raw["llm_preset"] = "hemat"
    blueprint = AgentBlueprint.from_dict(raw)
    if requested_preset == "seimbang":
        object.__setattr__(blueprint, "llm_preset", "seimbang")
    return blueprint


def _stored_blueprint(draft: Mapping[str, Any]) -> AgentBlueprint | None:
    raw = draft.get("blueprint")
    if not isinstance(raw, Mapping):
        return None
    try:
        return _parse_blueprint(raw)
    except (ValueError, TypeError, AttributeError, KeyError):
        return None


def _normalize_text(value: Any) -> str:
    text = str(value or "").casefold()
    for char in ("&", "-", "_", "/"):
        text = text.replace(char, " ")
    return " ".join(text.split())


def _fallback_template() -> AgentTemplate:
    found = agent_templates.find_template(_DEFAULT_TEMPLATE_ID)
    if found is not None:
        return found
    return agent_templates.template_catalog()[0]


def _template_for_vertical(vertical: Any) -> AgentTemplate | None:
    raw = str(vertical or "").strip()
    if not raw:
        return None
    direct = agent_templates.find_template(raw)
    if direct is not None:
        return direct
    key = _normalize_text(raw)
    alias = _VERTICAL_ALIASES.get(key)
    if alias:
        found = agent_templates.find_template(alias)
        if found is not None:
            return found
    for template in agent_templates.template_catalog():
        candidates = (template.template_id, template.vertical, *template.industries)
        for candidate in candidates:
            ckey = _normalize_text(candidate)
            if not ckey:
                continue
            if key == ckey or key in ckey or ckey in key:
                return template
    return None


def _template_for_row(
    row: Mapping[str, Any], draft: Mapping[str, Any]
) -> AgentTemplate:
    template = _template_for_vertical(row.get("vertical"))
    if template is not None:
        return template
    draft_tid = draft.get("template_id")
    if isinstance(draft_tid, str) and draft_tid.strip():
        found = agent_templates.find_template(draft_tid)
        if found is not None:
            return found
    return _fallback_template()


def _matching_template(
    row: Mapping[str, Any],
    draft: Mapping[str, Any],
    blueprint: AgentBlueprint | None,
    *,
    vertical: Any = None,
) -> AgentTemplate:
    if blueprint is not None and blueprint.template_id:
        found = agent_templates.find_template(blueprint.template_id)
        if found is not None:
            return found
    target_vertical = vertical if vertical is not None else row.get("vertical")
    template = _template_for_vertical(target_vertical)
    if template is not None:
        return template
    return _template_for_row(row, draft)


def _clip_text(value: str, max_len: int) -> str:
    text = value.strip()
    if len(text) <= max_len:
        return text
    return text[:max_len].strip() or text[:max_len]


def _synthesize_blueprint(
    row: Mapping[str, Any], draft: Mapping[str, Any]
) -> AgentBlueprint:
    template = _template_for_row(row, draft)
    blueprint = template.to_blueprint()
    changes: dict[str, Any] = {}

    name = row.get("name")
    if isinstance(name, str) and name.strip():
        changes["agent_name"] = _clip_text(name, 120)

    greeting = draft.get("greeting")
    if isinstance(greeting, str) and greeting.strip():
        changes["greeting"] = _clip_text(greeting, 1000)

    persona = draft.get("persona")
    if isinstance(persona, Mapping):
        focus = persona.get("business_focus")
        if isinstance(focus, str) and focus.strip():
            changes["business_focus"] = _clip_text(focus, 2000)

    language = draft.get("language")
    if isinstance(language, str) and language.strip().lower() in ("id", "en", "multi"):
        changes["language"] = language.strip().lower()

    if changes:
        blueprint = replace(blueprint, **changes)
    return blueprint


def _blueprint_of(row: Mapping[str, Any], draft: Mapping[str, Any]) -> AgentBlueprint:
    stored = _stored_blueprint(draft)
    if stored is not None:
        return stored
    return _synthesize_blueprint(row, draft)


def _blueprint_response(row: Mapping[str, Any], draft: Mapping[str, Any]) -> dict[str, Any]:
    blueprint = _blueprint_of(row, draft)
    published_raw = draft.get("blueprint_published")
    published = dict(published_raw) if isinstance(published_raw, dict) else None
    return {
        "blueprint": blueprint.to_dict(),
        _PLAN_KEY: _PLAN_VALUE,
        "published": published,
        "features": _oss_features(),
    }


# ---------------------------------------------------------------- templates --


def _template_summary(template: AgentTemplate) -> dict[str, Any]:
    summary = template.to_summary()
    summary["recommended_plan"] = ""
    return summary


def _template_detail(template: AgentTemplate) -> dict[str, Any]:
    detail = template.to_dict()
    detail["recommended_plan"] = ""
    return detail


def _template_flow(template: AgentTemplate) -> dict[str, Any]:
    workflow = template.to_workflow()
    nodes: list[dict[str, Any]] = []
    for node in workflow.nodes:
        payload = node.to_payload()
        payload["node_id"] = node.node_id
        nodes.append(payload)
    edges = [edge.to_payload() for edge in workflow.edges]
    return {"nodes": nodes, "edges": edges}


class TemplateApplyBody(BaseModel):
    voice_id: str | None = None
    agent_name: str | None = None


@router.get("/agents/templates")
def list_templates(
    request: Request, q: str = "", vertical: str = ""
) -> dict[str, Any]:
    _tid_or_http(request)
    rows = agent_templates.filter_templates(q=q, vertical=vertical)
    return {
        "templates": [_template_summary(template) for template in rows],
        _PLAN_KEY: _PLAN_VALUE,
        "can_use": True,
        "note": "",
    }


@router.get("/agents/templates/{template_id}")
def get_template(template_id: str, request: Request) -> dict[str, Any]:
    _tid_or_http(request)
    template = agent_templates.find_template(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="template not found")
    return {
        "template": _template_detail(template),
        "flow": _template_flow(template),
        _PLAN_KEY: _PLAN_VALUE,
        "can_use": True,
    }


@router.post("/agents/templates/{template_id}/apply")
def apply_template(
    template_id: str, request: Request, body: TemplateApplyBody | None = None
) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    template = agent_templates.find_template(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="template not found")
    payload = body or TemplateApplyBody()
    voice_id = (payload.voice_id or "").strip() or DEFAULT_REALTIME_MODEL
    try:
        blueprint = template.to_blueprint(voice_id=voice_id)
        if payload.agent_name is not None:
            name = payload.agent_name.strip()
            if not name:
                raise ValueError("Agent name is required")
            blueprint = replace(blueprint, agent_name=name)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail=f"Template tidak bisa diterapkan: {exc}"
        ) from None
    draft = _draft_of(row)
    _patch_draft(
        tenant_id,
        _synced_draft(draft, blueprint),
        "could not save the blueprint",
    )
    return {
        "blueprint": blueprint.to_dict(),
        "template_id": template.template_id,
        "warnings": [],
    }


# ----------------------------------------------------------------- blueprint --


class BlueprintBody(BaseModel):
    blueprint: Any = None


@router.get("/agents/me/blueprint")
def get_blueprint(request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    return _blueprint_response(row, _draft_of(row))


@router.put("/agents/me/blueprint")
def put_blueprint(request: Request, body: BlueprintBody) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    if not isinstance(body.blueprint, Mapping):
        raise HTTPException(
            status_code=422,
            detail="Blueprint tidak valid: agent settings must be an object",
        )
    try:
        blueprint = _parse_blueprint(body.blueprint)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(
            status_code=422, detail=f"Blueprint tidak valid: {exc}"
        ) from None
    saved_at = _iso_now()
    draft = _draft_of(row)
    _patch_draft(
        tenant_id,
        _synced_draft(draft, blueprint),
        "could not save the blueprint",
    )
    return {"blueprint": blueprint.to_dict(), "warnings": [], "saved_at": saved_at}


@router.post("/agents/me/blueprint/publish")
def publish_blueprint(request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    raw_blueprint = draft.get("blueprint")
    if raw_blueprint is not None:
        try:
            blueprint = _parse_blueprint(raw_blueprint)
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            raise HTTPException(
                status_code=422, detail=f"Blueprint tidak valid: {exc}"
            ) from None
    else:
        blueprint = _synthesize_blueprint(row, draft)

    published_at = _iso_now()
    agent_id = f"oss-{tenant_id[:8]}"
    published_meta = {
        "agent_id": agent_id,
        "status": "active",
        "published_at": published_at,
    }
    new_draft = _synced_draft(draft, blueprint)
    new_draft["blueprint_published"] = published_meta
    cols = {
        "agent_config_draft": new_draft,
        "agent_config": _published_config(row.get("agent_config"), blueprint),
        "config_published_at": published_at,
    }
    if not _patch_tenant(tenant_id, cols):
        raise HTTPException(status_code=502, detail="could not publish the blueprint")
    return {
        "published": True,
        "agent_id": agent_id,
        "status": "active",
        "warnings": [],
        "published_at": published_at,
    }


# --------------------------------------------------------------- llm presets --


@router.get("/agents/llm-presets")
def list_llm_presets(request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    current = blueprint.llm_preset
    if current not in _LLM_PRESET_CODES:
        current = "hemat"
    return {
        "presets": [dict(item) for item in _LLM_PRESET_ROWS],
        "current": current,
        _PLAN_KEY: _PLAN_VALUE,
    }


# ----------------------------------------------------------------- procedures --


def _procedure_rows(blueprint: AgentBlueprint) -> list[dict[str, Any]]:
    return [item.to_dict() for item in blueprint.procedures]


@router.get("/agents/me/procedures")
def list_procedures(request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    return {
        "procedures": _procedure_rows(blueprint),
        "limit": _oss_features()["procedures_max"],
        "synced": False,
    }


@router.post("/agents/me/procedures/compile")
def compile_procedures(request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    active = [item for item in blueprint.procedures if item.enabled]
    lines: list[str] = []
    if active:
        lines.append("## SOP & Alur Kerja")
        for procedure in active:
            lines.append("")
            lines.append(f"### {procedure.name}")
            if procedure.trigger.strip():
                lines.append(f"**Dipakai saat:** {procedure.trigger.strip()}")
            for index, step in enumerate(procedure.steps, start=1):
                lines.append(f"{index}. {step}")
    prompt = "\n".join(lines)
    compiled = [
        {
            "procedure_id": item.procedure_id,
            "name": item.name,
            "payload": item.to_payload(),
        }
        for item in active
    ]
    return {
        "compiled_prompt": prompt,
        "procedure_count": len(active),
        "compiled": compiled,
        "synced": False,
        "warnings": [],
    }


@router.post("/agents/me/procedures")
def create_procedure(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    if len(blueprint.procedures) >= _oss_features()["procedures_max"]:
        raise HTTPException(status_code=422, detail="Batas SOP sudah tercapai.")
    try:
        procedure = AgentProcedure.from_dict(body)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=f"SOP tidak valid: {exc}") from None
    if any(
        item.procedure_id == procedure.procedure_id for item in blueprint.procedures
    ):
        raise HTTPException(status_code=409, detail="procedure already exists")
    try:
        updated = replace(blueprint, procedures=(*blueprint.procedures, procedure))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"SOP tidak valid: {exc}") from None
    _patch_draft(
        tenant_id,
        _blueprint_draft(draft, updated),
        "could not save the blueprint",
    )
    return {
        "procedure": procedure.to_dict(),
        "procedures": _procedure_rows(updated),
    }


@router.patch("/agents/me/procedures/{procedure_id}")
def update_procedure(
    procedure_id: str, request: Request, body: dict[str, Any]
) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    index = next(
        (
            position
            for position, item in enumerate(blueprint.procedures)
            if item.procedure_id == procedure_id
        ),
        None,
    )
    if index is None:
        raise HTTPException(status_code=404, detail="procedure not found")
    existing = blueprint.procedures[index]
    if "procedure_id" in body and str(body.get("procedure_id") or "") != procedure_id:
        raise HTTPException(
            status_code=422, detail="SOP tidak valid: procedure_id tidak boleh diubah"
        )
    candidate = {**existing.to_dict(), **body}
    candidate["procedure_id"] = procedure_id
    try:
        updated_procedure = AgentProcedure.from_dict(candidate)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=f"SOP tidak valid: {exc}") from None
    procedures = list(blueprint.procedures)
    procedures[index] = updated_procedure
    try:
        updated = replace(blueprint, procedures=tuple(procedures))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"SOP tidak valid: {exc}") from None
    _patch_draft(
        tenant_id,
        _blueprint_draft(draft, updated),
        "could not save the blueprint",
    )
    return {
        "procedure": updated_procedure.to_dict(),
        "procedures": _procedure_rows(updated),
    }


@router.delete("/agents/me/procedures/{procedure_id}")
def delete_procedure(procedure_id: str, request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    remaining = [
        item for item in blueprint.procedures if item.procedure_id != procedure_id
    ]
    if len(remaining) == len(blueprint.procedures):
        raise HTTPException(status_code=404, detail="procedure not found")
    updated = replace(blueprint, procedures=tuple(remaining))
    _patch_draft(
        tenant_id,
        _blueprint_draft(draft, updated),
        "could not save the blueprint",
    )
    return {
        "deleted": True,
        "procedure_id": procedure_id,
        "procedures": _procedure_rows(updated),
    }


# ------------------------------------------------------------------- insights --


@router.get("/agents/me/insights/topics")
def insights_topics(request: Request, days: int = 28) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    _require_row(tenant_id)
    _ = days
    return {
        "source": "kosong",
        "topics": [],
        "sentiment": {"positif": 0, "netral": 0, "negatif": 0},
        "conversations": 0,
        "note": "Belum ada ringkasan percakapan yang tercatat.",
    }


@router.get("/agents/me/insights/evaluations")
def insights_evaluations(request: Request, days: int = 28) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    _ = days
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    criteria = [
        {
            "criterion_id": criterion.criterion_id,
            "name": criterion.name,
            "pass": 0,
            "fail": 0,
            "average_score": None,
        }
        for criterion in blueprint.evaluation.criteria
    ]
    return {
        "criteria": criteria,
        "recent": [],
        "conversations_checked": 0,
        "note": "Belum ada ringkasan percakapan yang tercatat.",
    }


# ------------------------------------------------------------ automated tests --


class RunTestsBody(BaseModel):
    test_ids: list[str] | None = None
    simulate: bool = True


def _stored_scenarios(draft: Mapping[str, Any]) -> list[AgentTestScenario]:
    raw = draft.get("test_scenarios")
    if not isinstance(raw, list):
        return []
    scenarios: list[AgentTestScenario] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        try:
            scenarios.append(AgentTestScenario.from_dict(item))
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
    return scenarios


def _scenario_rows(scenarios: Sequence[AgentTestScenario]) -> list[dict[str, Any]]:
    return [item.to_dict() for item in scenarios]


def _suggested_scenarios(
    row: Mapping[str, Any],
    draft: Mapping[str, Any],
    blueprint: AgentBlueprint,
) -> list[dict[str, Any]]:
    vertical = _tenant_context(row).get("vertical") or row.get("vertical")
    template = _matching_template(row, draft, blueprint, vertical=vertical)
    rows: list[dict[str, Any]] = []
    for scenario in template.test_scenarios:
        item = scenario.to_dict()
        item["template_id"] = template.template_id
        rows.append(item)
    return rows


def _stored_results(draft: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = draft.get("test_results")
    if not isinstance(raw, list):
        return []
    return [dict(item) for item in raw if isinstance(item, Mapping)]


def _public_result(item: Mapping[str, Any]) -> dict[str, Any]:
    details_raw = item.get("details")
    details = (
        [str(value) for value in details_raw if str(value)]
        if isinstance(details_raw, list)
        else []
    )
    status = str(item.get("status") or "gagal")
    if status not in ("lulus", "perlu_perbaikan", "gagal"):
        status = "perlu_perbaikan"
    return {
        "test_id": str(item.get("test_id") or ""),
        "name": str(item.get("name") or ""),
        "status": status,
        "summary": str(item.get("summary") or ""),
        "details": details,
    }


def _test_limits(draft: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "used": len(_stored_results(draft)),
        "limit": None,
        "remaining": None,
        "cycle_key": "self_hosted",
    }


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def _filter_results_by_days(
    rows: Sequence[dict[str, Any]], days: int
) -> list[dict[str, Any]]:
    window = days if isinstance(days, int) and days > 0 else 30
    cutoff = datetime.now(timezone.utc) - timedelta(days=window)
    selected: list[dict[str, Any]] = []
    for item in rows:
        stamp = _parse_timestamp(item.get("ran_at", item.get("created_at")))
        if stamp is None or stamp >= cutoff:
            selected.append(item)
    return selected


def _select_run_scenarios(
    draft: Mapping[str, Any],
    test_ids: Sequence[str] | None,
    row: Mapping[str, Any],
    blueprint: AgentBlueprint,
) -> list[AgentTestScenario]:
    custom = _stored_scenarios(draft)
    if test_ids:
        suggested = _suggested_scenarios(row, draft, blueprint)
        suggested_scenarios: list[AgentTestScenario] = []
        for item in suggested:
            try:
                suggested_scenarios.append(AgentTestScenario.from_dict(item))
            except (ValueError, TypeError, AttributeError, KeyError):
                continue
        by_id = {item.test_id: item for item in (*suggested_scenarios, *custom)}
        selected: list[AgentTestScenario] = []
        seen: set[str] = set()
        for test_id in test_ids:
            scenario = by_id.get(str(test_id))
            if scenario is not None and scenario.test_id not in seen:
                selected.append(scenario)
                seen.add(scenario.test_id)
        return selected
    return custom


def _replay_utterances(flow: dict[str, Any], utterances: list[str], locale: str):
    replay = getattr(flow_trace, "replay_utterances", None)
    if callable(replay):
        return replay(flow, utterances, locale=locale)
    return flow_trace.replay(flow, utterances, locale=locale)


def _trace_details(utterances: Sequence[str], outcome: Any) -> list[str]:
    details: list[str] = []
    turns = getattr(outcome, "turns", None) or []
    for index, turn in enumerate(turns, start=1):
        caller = str(getattr(turn, "caller", "") or "")
        if not caller and index - 1 < len(utterances):
            caller = str(utterances[index - 1])
        details.append(f'Giliran {index}: pelanggan berkata "{caller}".')
        need_name = str(getattr(turn, "need_name", "") or "")
        if need_name:
            details.append(f"Kebutuhan dikenali: {need_name}.")
        read = getattr(turn, "read", None) or []
        if read:
            details.append(
                "Data terbaca: " + ", ".join(str(item) for item in read) + "."
            )
        asked_label = str(getattr(turn, "asked_label", "") or "")
        if asked_label:
            details.append(f"Data ditanyakan: {asked_label}.")
        question = str(
            getattr(turn, "question", "") or getattr(turn, "next_question", "") or ""
        )
        if question:
            details.append(f"Pertanyaan berikutnya: {question}")
        stopped_reason = str(getattr(turn, "stopped_reason", "") or "")
        stopped = str(getattr(turn, "stopped", "") or "")
        if stopped:
            details.append(f"Percakapan berhenti: {stopped_reason or stopped}.")
    if not turns:
        for index, utterance in enumerate(utterances, start=1):
            details.append(f'Giliran {index}: pelanggan berkata "{utterance}".')
    if getattr(outcome, "escalates", False):
        label = str(getattr(outcome, "escalates_label", "") or "dialihkan ke staf")
        details.append(f"Eskalasi: {label}.")
    if not details and utterances:
        details.append(f'Giliran 1: pelanggan berkata "{utterances[0]}".')
    return details


def _execute_scenario(
    scenario: AgentTestScenario, flow: dict[str, Any], locale: str
) -> dict[str, Any]:
    utterances = [str(item) for item in scenario.utterances]
    try:
        outcome = _replay_utterances(flow, utterances, locale)
    except Exception as exc:  # noqa: BLE001 - one broken scenario must not fail the batch
        return {
            "test_id": scenario.test_id,
            "name": scenario.name,
            "status": "gagal",
            "summary": f"Simulasi gagal dijalankan: {type(exc).__name__}",
            "details": [],
        }
    details = _trace_details(utterances, outcome)
    if not utterances:
        status = "gagal"
        summary = "Skenario belum memiliki ucapan pelanggan."
    else:
        needs = flow.get("needs") if isinstance(flow, dict) else []
        active = [
            item
            for item in needs or []
            if isinstance(item, Mapping) and item.get("on", True)
        ]
        need_name = str(getattr(outcome, "need_name", "") or "")
        stopped = str(getattr(outcome, "stopped", "") or "")
        if not active:
            status = "perlu_perbaikan"
            summary = "Alur agen belum memiliki kebutuhan aktif untuk diuji."
        elif need_name and stopped == "over_limit":
            status = "perlu_perbaikan"
            summary = (
                f'Kebutuhan "{need_name}" dikenali, tetapi permintaan melewati '
                "batas data."
            )
        elif need_name:
            status = "lulus"
            summary = f'Kebutuhan "{need_name}" dikenali dari ucapan pelanggan.'
        else:
            status = "perlu_perbaikan"
            summary = "Belum ada kebutuhan alur yang cocok dengan ucapan skenario."
    return {
        "test_id": scenario.test_id,
        "name": scenario.name,
        "status": status,
        "summary": summary,
        "details": details,
    }


@router.get("/agents/tests")
def list_tests(request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    return {
        "scenarios": _scenario_rows(_stored_scenarios(draft)),
        "suggested": _suggested_scenarios(row, draft, blueprint),
        "limits": _test_limits(draft),
    }


@router.get("/agents/tests/results")
def list_test_results(request: Request, days: int = 30) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    filtered = _filter_results_by_days(_stored_results(draft), days)
    return {
        "results": [_public_result(item) for item in filtered],
        "limits": _test_limits(draft),
    }


@router.post("/agents/tests/run")
def run_tests(request: Request, body: RunTestsBody | None = None) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    blueprint = _blueprint_of(row, draft)
    payload = body or RunTestsBody()
    scenarios = _select_run_scenarios(draft, payload.test_ids, row, blueprint)
    flow, _migrated = _draft_flow(row)
    _tenant_context(row)
    language = str(draft.get("language") or "id").strip().lower()
    locale = language if language in ("id", "en") else "id"
    results = [_execute_scenario(scenario, flow, locale) for scenario in scenarios]
    if results:
        combined = [*results, *_stored_results(draft)][:_MAX_TEST_RESULTS]
        _patch_draft(
            tenant_id,
            {**draft, "test_results": combined},
            "could not save the test results",
        )
    warnings = [] if scenarios else ["Belum ada skenario uji yang dipilih."]
    return {
        "results": [_public_result(item) for item in results],
        "units_charged": 0,
        "warnings": warnings,
    }


@router.post("/agents/tests")
def create_test(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    scenarios = _stored_scenarios(draft)
    try:
        scenario = AgentTestScenario.from_dict(body)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(
            status_code=422, detail=f"Skenario uji tidak valid: {exc}"
        ) from None
    if any(item.test_id == scenario.test_id for item in scenarios):
        raise HTTPException(status_code=409, detail="test scenario already exists")
    updated = [*scenarios, scenario]
    _patch_draft(
        tenant_id,
        {**draft, "test_scenarios": _scenario_rows(updated)},
        "could not save the test scenarios",
    )
    return {
        "scenario": scenario.to_dict(),
        "scenarios": _scenario_rows(updated),
    }


@router.patch("/agents/tests/{test_id}")
def update_test(
    test_id: str, request: Request, body: dict[str, Any]
) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    scenarios = _stored_scenarios(draft)
    index = next(
        (
            position
            for position, item in enumerate(scenarios)
            if item.test_id == test_id
        ),
        None,
    )
    if index is None:
        raise HTTPException(status_code=404, detail="test scenario not found")
    existing = scenarios[index]
    if "test_id" in body and str(body.get("test_id") or "") != test_id:
        raise HTTPException(
            status_code=422,
            detail="Skenario uji tidak valid: test_id tidak boleh diubah",
        )
    candidate = {**existing.to_dict(), **body}
    candidate["test_id"] = test_id
    try:
        updated_scenario = AgentTestScenario.from_dict(candidate)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise HTTPException(
            status_code=422, detail=f"Skenario uji tidak valid: {exc}"
        ) from None
    scenarios[index] = updated_scenario
    _patch_draft(
        tenant_id,
        {**draft, "test_scenarios": _scenario_rows(scenarios)},
        "could not save the test scenarios",
    )
    return {
        "scenario": updated_scenario.to_dict(),
        "scenarios": _scenario_rows(scenarios),
    }


@router.delete("/agents/tests/{test_id}")
def delete_test(test_id: str, request: Request) -> dict[str, Any]:
    tenant_id = _tid_or_http(request)
    row = _require_row(tenant_id)
    draft = _draft_of(row)
    scenarios = _stored_scenarios(draft)
    remaining = [item for item in scenarios if item.test_id != test_id]
    if len(remaining) == len(scenarios):
        raise HTTPException(status_code=404, detail="test scenario not found")
    _patch_draft(
        tenant_id,
        {**draft, "test_scenarios": _scenario_rows(remaining)},
        "could not save the test scenarios",
    )
    return {
        "deleted": True,
        "test_id": test_id,
        "scenarios": _scenario_rows(remaining),
    }
