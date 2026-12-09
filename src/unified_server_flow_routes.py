"""Router Alur agen dan Otomasi (D-19).

Prefix `/api` (kena `_jwt_middleware` dan resolusi tenant yang sama dengan
router agen). Alur disimpan di `agent_config_draft.flow` sehingga satu tombol
Terbitkan memakai `publish_agent_config()` yang sudah ada dan atomik — tidak ada
RPC kedua. Otomasi memakai tabel sendiri karena punya status dan log jalan.

Kontrak:
  GET    /api/agents/me/flow              alur draf + terbit (+ hasil migrasi)
  PATCH  /api/agents/me/flow              simpan draf
  POST   /api/agents/me/flow/preview      instruksi hasil renderer backend
  GET    /api/agents/me/flow/catalog      katalog pilihan untuk UI
  GET    /api/automations                 daftar + jumlah jalan 7 hari
  GET    /api/automations/templates       galeri template
  POST   /api/automations                 buat dari template atau kosong
  GET    /api/automations/{id}            satu otomasi
  PATCH  /api/automations/{id}            simpan draf
  POST   /api/automations/{id}/activate   periksa di server lalu aktifkan
  POST   /api/automations/{id}/off        nonaktifkan
  DELETE /api/automations/{id}            buang
  POST   /api/automations/{id}/dry-run    uji interaktif tanpa kirim apa pun
"""
from __future__ import annotations

import json
import os
import re
from uuid import UUID, uuid4
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from src.flow import render as flow_render
from src.flow import trace as flow_trace
from src.flow import schema as flow_schema
from src.inbox_text import number_digits
from src.tenant_scope import TenantResolutionError, resolve_tenant_strict

router = APIRouter(prefix="/api", tags=["flow"])

_TENANT_COLS = (
    "id,name,vertical,status,agent_config,agent_config_draft,workflow_config,"
    "config_published_at,automation_enabled"
)
_AUTOMATION_COLS = "id,tenant_id,template_id,status,live,draft,audience,created_at,updated_at,activated_at"


# --------------------------------------------------------------- transport --


def _tid(request: Request) -> str:
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        if exc.kind == "infra":
            raise HTTPException(status_code=503, detail="tenant store unreachable — reload the page")
        raise HTTPException(status_code=403, detail="no tenant")


def _headers() -> dict[str, str]:
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
           or os.environ.get("SUPABASE_ANON_KEY", "").strip())
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _rest(path: str) -> str:
    return f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/{path}"


def _tenant_row(tenant_id: str) -> dict[str, Any] | None:
    r = httpx.get(_rest("tenants"), params={"select": _TENANT_COLS, "id": f"eq.{tenant_id}",
                                           "limit": "1"}, headers=_headers(), timeout=10.0)
    if r.status_code >= 400:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _patch_tenant(tenant_id: str, cols: dict[str, Any]) -> bool:
    r = httpx.patch(_rest("tenants"), params={"id": f"eq.{tenant_id}"}, headers=_headers(),
                    json=cols, timeout=10.0)
    return r.status_code < 300


def _select(table: str, params: dict[str, Any]) -> list[dict[str, Any]] | None:
    r = httpx.get(_rest(table), params=params, headers=_headers(), timeout=10.0)
    if r.status_code >= 400:
        return None
    return r.json() or []


def _insert(table: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    headers = dict(_headers())
    headers["Prefer"] = "return=representation"
    r = httpx.post(_rest(table), headers=headers, json=payload, timeout=10.0)
    if r.status_code >= 300:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _update(table: str, row_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    headers = dict(_headers())
    headers["Prefer"] = "return=representation"
    r = httpx.patch(_rest(table), params={"id": f"eq.{row_id}"}, headers=headers,
                    json=payload, timeout=10.0)
    if r.status_code >= 300:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _delete(table: str, row_id: str) -> bool:
    r = httpx.delete(_rest(table), params={"id": f"eq.{row_id}"}, headers=_headers(), timeout=10.0)
    return r.status_code < 300


# ------------------------------------------------------- konteks & kesiapan --


def _hours_ready(agent: dict[str, Any], workflow: dict[str, Any]) -> bool:
    kb = agent.get("kb_basic") if isinstance(agent.get("kb_basic"), dict) else {}
    if str(kb.get("business_hours") or "").strip():
        return True
    hours = workflow.get("hours") if isinstance(workflow.get("hours"), dict) else {}
    return bool(hours.get("open") and hours.get("close")) or hours.get("mode") == "24"


def _tenant_context(row: dict[str, Any]) -> dict[str, Any]:
    """Fakta tenant untuk pemeriksaan otomasi. Dipakai server, bukan UI."""
    published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    agent = {**published, **draft}
    hours_ready = _hours_ready(agent, workflow)
    # D-B: rilis pertama mengabari tim lewat email pemilik, yang selalu ada selama
    # akun punya email. WhatsApp admin baru dipakai setelah nomornya terverifikasi.
    admin_channel_ready = True
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "vertical": row.get("vertical") or "",
        "status": row.get("status"),
        "hours_ready": hours_ready,
        "admin_channel_ready": admin_channel_ready,
        "admin_channel": "email",
        "automation_enabled": bool(row.get("automation_enabled", True)),
    }


def _webhook_configured(tenant: str) -> bool:
    rows = _select('automation_webhook_credentials', {'select': 'tenant_id', 'tenant_id': f'eq.{tenant}', 'limit': '1'})
    if rows is None:
        raise HTTPException(503, detail='webhook_settings_unavailable')
    return bool(rows)


def _webhook_owner(request: Request) -> str:
    from src.tenant_scope import _sub_from_request

    actor = _sub_from_request(request)
    if not actor:
        raise HTTPException(401, detail='authenticated_owner_required')
    tenant = _tid(request)
    rows = _select('tenants', {'select': 'id', 'id': f'eq.{tenant}', 'owner_id': f'eq.{actor}', 'limit': '1'})
    if rows is None:
        raise HTTPException(503, detail='webhook_settings_unavailable')
    if not rows:
        raise HTTPException(403, detail='owner_required')
    return tenant


class WebhookSigningKey(BaseModel):
    signing_key: SecretStr


@router.get('/integrations/automation-webhook')
def webhook_settings(request: Request):
    return {'configured': _webhook_configured(_webhook_owner(request))}


@router.put('/integrations/automation-webhook')
def save_webhook_settings(request: Request, body: WebhookSigningKey):
    tenant = _webhook_owner(request)
    key = body.signing_key.get_secret_value()
    if not 32 <= len(key) <= 256 or not key.isascii() or not key.isprintable() or key != key.strip():
        raise HTTPException(422, detail='invalid_signing_key')
    r = httpx.post(_rest('automation_webhook_credentials'), params={'on_conflict': 'tenant_id'},
                   headers={**_headers(), 'Prefer': 'resolution=merge-duplicates,return=minimal'},
                   json={'tenant_id': tenant, 'signing_key': key}, timeout=10)
    if r.status_code >= 300:
        raise HTTPException(503, detail='webhook_settings_unavailable')
    return {'configured': True}


def _published_flow(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    return flow_schema.flow_from_tenant(published, workflow, vertical=str(row.get("vertical") or ""))


def _draft_flow(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    workflow = row.get("workflow_config") if isinstance(row.get("workflow_config"), dict) else {}
    return flow_schema.flow_from_tenant(draft, workflow, vertical=str(row.get("vertical") or ""))


def _flow_checks(flow: dict[str, Any], ctx: dict[str, Any],
                 automations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pemeriksaan tetap alur (K20). Error menahan Terbitkan; warn tidak."""
    found: list[dict[str, Any]] = []
    active = [n for n in flow.get("needs") or [] if n.get("on")]
    if not active:
        found.append({"level": "warn", "text": "Belum ada kebutuhan aktif. Agen hanya menjawab dari Pengetahuan."})
    for need in active:
        name = need.get("name") or ""
        if not name.strip():
            found.append({"level": "error", "need": need.get("id"), "text": "Ada kebutuhan tanpa nama."})
        if not need.get("when"):
            found.append({"level": "error", "need": need.get("id"),
                          "text": f"{name or 'Kebutuhan'}: tambahkan minimal satu contoh ucapan pelanggan."})
        if need.get("action") == "capture" and not any(f.get("req") for f in need.get("fields") or []):
            found.append({"level": "error", "need": need.get("id"),
                          "text": f"{name or 'Kebutuhan'}: tentukan minimal satu data wajib untuk dicatat."})
        for fld in need.get("fields") or []:
            if not str(fld.get("label") or "").strip():
                found.append({"level": "error", "need": need.get("id"),
                              "text": f"{name or 'Kebutuhan'}: ada data tanpa nama."})
            if fld.get("type") == "choice":
                options = [o for o in fld.get("options") or [] if str(o).strip()]
                if len(options) < 2:
                    found.append({"level": "error", "need": need.get("id"),
                                  "text": f"{name or 'Kebutuhan'}: pilihan \"{fld.get('label')}\" butuh minimal dua opsi."})
        if need.get("action") == "link" and not str(need.get("link") or "").startswith(("http://", "https://")):
            found.append({"level": "error", "need": need.get("id"),
                          "text": f"{name or 'Kebutuhan'}: isi tautan yang dikirim, diawali https://"})
        if need.get("automation"):
            target = next((a for a in automations if a.get("id") == need["automation"]), None)
            if target is None:
                found.append({"level": "error", "need": need.get("id"),
                              "text": f"{name or 'Kebutuhan'}: otomasi yang dipilih sudah dihapus."})
            elif target.get("status") != "active":
                found.append({"level": "warn", "need": need.get("id"),
                              "text": f"{name or 'Kebutuhan'}: otomasi \"{(target.get('live') or target.get('draft') or {}).get('name', '')}\" "
                                      f"masih {'nonaktif' if target.get('status') == 'off' else 'draf'}, jadi belum berjalan."})
    seen: dict[str, str] = {}
    for need in active:
        for phrase in need.get("when") or []:
            key = str(phrase).strip().lower()
            if key and key in seen and seen[key] != need.get("id"):
                found.append({"level": "warn", "need": need.get("id"),
                              "text": f'Ucapan "{phrase}" dipakai dua kebutuhan. Agen bisa salah pilih.'})
            seen[key] = str(need.get("id") or "")
    if not ctx.get("hours_ready"):
        found.append({"level": "warn", "tab": "pengetahuan",
                      "text": "Jam layanan belum diisi di Pengetahuan, jadi aturan di luar jam belum berlaku."})
    for error in flow_schema.validate_flow(flow):
        found.append({"level": "error", "text": error})
    return found


def _automations(tenant_id: str) -> list[dict[str, Any]]:
    rows = _select("automations", {
        "select": _AUTOMATION_COLS, "tenant_id": f"eq.{tenant_id}",
        "order": "created_at.asc", "limit": "200",
    })
    return rows or []


def _run_counts(tenant_id: str) -> dict[str, int]:
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    rows = _select("automation_runs", {
        "select": "automation_id", "tenant_id": f"eq.{tenant_id}",
        "started_at": f"gte.{since}", "limit": "2000",
    }) or []
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get("automation_id") or "")
        counts[key] = counts.get(key, 0) + 1
    return counts


def _automation_view(row: dict[str, Any], counts: dict[str, int]) -> dict[str, Any]:
    live = row.get("live") if isinstance(row.get("live"), dict) else {}
    draft = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    return {
        "id": row.get("id"),
        "template_id": row.get("template_id"),
        "status": row.get("status"),
        "audience": row.get("audience"),
        "live": live,
        "draft": draft,
        "dirty": live != draft,
        "runs_7d": counts.get(str(row.get("id")), 0),
        "activated_at": row.get("activated_at"),
        "updated_at": row.get("updated_at"),
    }


# ------------------------------------------------------------------ models --


class FlowPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flow: dict[str, Any] = Field(...)


class ApplyTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: str
    vertical: str = ""
    # Existing Studio/editor clients can apply a template without changing the contact.
    admin_phone: str = ""
    request_id: UUID | None = None
    replace_existing: bool = False


class OnboardingTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Deprecated client field, accepted for old dashboard bundles but ignored:
    # the business always comes from the verified session.
    tenant_id: UUID | None = None
    template: str
    admin_phone: str = Field(max_length=32)
    request_id: UUID


class FlowTest(BaseModel):
    """Uji agen: ucapan pelanggan yang akan diputar ulang (F8)."""

    utterances: list[str] = Field(default_factory=list, max_length=40)
    flow: dict[str, Any] | None = None


class FlowPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flow: dict[str, Any] | None = None


class AutomationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: str = ""
    status: str = "draft"


class AutomationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: dict[str, Any] | None = None
    status: str | None = None


class DryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: dict[str, str] = Field(default_factory=dict)
    sample: dict[str, Any] = Field(default_factory=dict)


# ------------------------------------------------------------------- alur ---


@router.get("/agents/me/flow")
def get_flow(request: Request) -> dict[str, Any]:
    tenant_id = _tid(request)
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    ctx = _tenant_context(row)
    draft, draft_migrated = _draft_flow(row)
    published, published_migrated = _published_flow(row)
    automations = _automations(tenant_id)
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
def patch_flow(request: Request, body: FlowPatch) -> dict[str, Any]:
    tenant_id = _tid(request)
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    flow, coerce_errors = flow_schema.coerce_flow(body.flow)
    errors = coerce_errors + flow_schema.validate_flow(flow)
    if errors:
        raise HTTPException(status_code=422, detail={"errors": errors})
    draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
    updated = {**draft, "flow": flow}
    if not _patch_tenant(tenant_id, {"agent_config_draft": updated}):
        raise HTTPException(status_code=502, detail="could not save the flow draft")
    ctx = _tenant_context(row)
    published, _ = _published_flow(row)
    return {
        "draft": flow,
        "published": published,
        "dirty": flow != published,
        "checks": _flow_checks(flow, ctx, _automations(tenant_id)),
    }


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

    row = _tenant_row(tenant_id)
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
    result = _install_agent_template({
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
        _save_flow_without_presets(tenant_id, row, flow, phone)
        result = {"draft": flow, "automations_installed": [], "notes": [
            "Alur tersimpan. Otomasi belum terpasang. Coba pasang lagi setelah layanan tersedia."
        ]}
    return {**result, "checks": _flow_checks(result["draft"], ctx, _automations(tenant_id))}


@router.post("/agents/me/flow/preview")
def preview_flow(request: Request, body: FlowPreview) -> dict[str, Any]:
    """Instruksi hasil renderer backend untuk satu alur (draf yang sedang disunting)."""
    tenant_id = _tid(request)
    row = _tenant_row(tenant_id)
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
        for a in _automations(tenant_id)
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
    row = _tenant_row(tenant_id)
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


# --------------------------------------------------------------- otomasi ---


@router.get("/automations")
def list_automations(request: Request) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _automations(tenant_id)
    if not rows and _select("automations", {"select": "id", "tenant_id": f"eq.{tenant_id}",
                                            "limit": "1"}) is None:
        raise HTTPException(status_code=503, detail="automation could not be read — reload the page")
    counts = _run_counts(tenant_id)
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
    row = _tenant_row(tenant_id)
    if row is None:
        raise HTTPException(status_code=503, detail="tenant could not be read — reload the page")
    version = (automation_version.from_template(body.template_id)
               if body.template_id else automation_version.blank())
    audience = automation_version.audience_of(version["steps"])
    status = body.status if body.status in ("draft", "active", "off") else "draft"
    if not automation_version.require_draft_first(audience, status, None):
        raise HTTPException(status_code=409, detail="otomasi ke pelanggan selalu mulai sebagai draf")
    created = _insert("automations", {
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
    rows = _select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    row = rows[0]
    ctx = _tenant_context(_tenant_row(tenant_id) or {})
    from src.automation import version as automation_version

    draft = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    if any(s.get('type') == 'webhook' for s in automation_version.walk(draft.get('steps') or [])):
        ctx['webhook_ready'] = _webhook_configured(tenant_id)
    others = [{"id": a.get("id"), "name": (a.get("live") or a.get("draft") or {}).get("name", ""),
               "status": a.get("status")} for a in _automations(tenant_id) if a.get("id") != automation_id]
    counts = _run_counts(tenant_id)
    recent = _select('automation_runs', {'select':'skipped_reason,status', 'tenant_id':f'eq.{tenant_id}',
                      'automation_id':f'eq.{automation_id}', 'order':'started_at.desc', 'limit':'1'}) if counts.get(automation_id) else []
    last = (recent or [{}])[0]
    channel_hold = last.get('skipped_reason') if last.get('status') == 'skipped' else None
    return {
        **_automation_view(row, counts),
        'last_channel_hold': channel_hold if channel_hold in ('channel_transition','official_customer_workflow_not_enabled') else None,
        'recent_effects': _select('automation_effects', {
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
    rows = _select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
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
    updated = _update("automations", automation_id, payload)
    if updated is None:
        raise HTTPException(status_code=502, detail="could not save the automation")
    return _automation_view(updated, _run_counts(tenant_id))


@router.post("/automations/{automation_id}/activate")
def activate_automation(request: Request, automation_id: str) -> dict[str, Any]:
    from src.automation import version as automation_version

    tenant_id = _tid(request)
    rows = _select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    row = rows[0]
    draft = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    ctx = _tenant_context(_tenant_row(tenant_id) or {})
    if any(s.get('type') == 'webhook' for s in automation_version.walk(draft.get('steps') or [])):
        ctx['webhook_ready'] = _webhook_configured(tenant_id)
    others = [{"id": a.get("id"), "name": (a.get("live") or a.get("draft") or {}).get("name", ""),
               "status": a.get("status")} for a in _automations(tenant_id) if a.get("id") != automation_id]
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
    updated = _update("automations", automation_id, {
        "live": draft,
        "status": "active",
        "audience": automation_version.audience_of(draft.get("steps") or []),
        "activated_at": datetime.now(timezone.utc).isoformat(),
    })
    if updated is None:
        raise HTTPException(status_code=502, detail="could not enable the automation")
    return _automation_view(updated, _run_counts(tenant_id))


@router.post("/automations/{automation_id}/off")
def deactivate_automation(request: Request, automation_id: str) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _select("automations", {"select": "id", "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    updated = _update("automations", automation_id, {"status": "off"})
    if updated is None:
        raise HTTPException(status_code=502, detail="could not disable the automation")
    return _automation_view(updated, _run_counts(tenant_id))


@router.delete("/automations/{automation_id}")
def delete_automation(request: Request, automation_id: str) -> dict[str, Any]:
    tenant_id = _tid(request)
    rows = _select("automations", {"select": "id", "id": f"eq.{automation_id}",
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
    rows = _select("automations", {"select": _AUTOMATION_COLS, "id": f"eq.{automation_id}",
                                   "tenant_id": f"eq.{tenant_id}", "limit": "1"})
    if not rows:
        raise HTTPException(status_code=404, detail="automation not found")
    row = rows[0]
    version = row.get("draft") if isinstance(row.get("draft"), dict) else {}
    ctx = _tenant_context(_tenant_row(tenant_id) or {})
    now = datetime.now(timezone.utc)
    variables = _sample_variables(body.sample, ctx)
    context = automation_engine.Context(
        variables=variables,
        recipient=str(body.sample.get("nomor") or "628000000000"),
        hours_open=_hours_open(_tenant_row(tenant_id) or {}),
    )
    result, transport = automation_engine.dry_run(
        version, now=now, context=context, answers=body.answers,
        automations=_automations(tenant_id),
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
