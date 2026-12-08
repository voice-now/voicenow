"""INT-04 — Router agen: draft/publish config (docs/17 §4-§5, §7).

Endpoint (semua otomatis kena _jwt_middleware karena prefix /api):
  GET  /api/agents/me          → {draft, published, workflow, readiness[], dirty, ...}
  PATCH /api/agents/me/config  → edit partial section (persona_id|language|persona|voice|rules|
                                  workflow|greeting), tulis agent_config_draft/workflow_config
  POST /api/agents/me/publish  → authorize draft, sync the voice provider and confirm the receipt

VP-06B: `persona_id` = slug/uuid voice_personas (docs/24 §3: agent_config.persona_id)
— divalidasi via src/services/voice_personas.get_persona (harus ada & is_active;
null/"" = clear). RPC publish menyalin jsonb utuh tanpa whitelist key, jadi
draft.persona_id otomatis ikut terbit dan GET /api/agents/me mengembalikannya.

Akses data: PostgREST + SERVICE_ROLE (fallback ANON) via httpx — supabase-py bukan
dependency repo (pola marketing_api). Pipeline TIDAK PERNAH membaca draft:
PATCH hanya menyentuh kolom agent_config_draft / workflow_config.
"""
from __future__ import annotations

import csv as _csv
import io as _io
import json
import os
import sys
import asyncio
import logging
from uuid import UUID, uuid4
import re as _re
from datetime import datetime as _datetime
from typing import Any, Literal

import httpx
from fastapi import Header, APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.contracts.d24 import DEFAULT_REALTIME_MODEL
from src.auth import get_bearer_token
from src.web_admin_auth import _require_admin
from src.tenant_scope import TenantResolutionError, resolve_tenant_strict

# The agent contract exposes one neutral realtime-model placeholder; providers
# may override it at publish time. Keeping it in the shared contract means the
# dashboard, provisioning and tests can never disagree.
DEFAULT_AGENT_MODEL = DEFAULT_REALTIME_MODEL


router = APIRouter(tags=["agents"])


def _tid_or_http(request: Request) -> str:
    """Resolve tenant atau raise HTTP yang jujur (FIX-01 opsi 2).

    403 = user valid tapi benar-benar tanpa tenant (UI: arahkan onboarding).
    503 = store tak terjangkau di semua jalur (UI: tombol muat ulang).
    """
    try:
        return resolve_tenant_strict(request)
    except TenantResolutionError as exc:
        if exc.kind == "infra":
            raise HTTPException(status_code=503, detail="tenant store tidak terjangkau — coba muat ulang halaman")
        raise HTTPException(status_code=403, detail="no tenant")

_AGENT_CONFIG_SECTIONS = ("persona", "greeting", "voice", "rules")


# ---------- pydantic models (extra=forbid → field asing ditolak 422) ----------

class VoiceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    style: Literal["ramah", "profesional", "santai"] | None = None
    nuance: str | None = Field(default=None, max_length=120)
    provider: Literal["omni"] | None = None
    model: str | None = None
    voice_id: str | None = Field(default=None, max_length=120)

    @field_validator("model")
    @classmethod
    def elevenlabs_model(cls, value):
        # D-24: satu-satunya model voice adalah ElevenLabs ElevenAgents.
        if value is not None and value != DEFAULT_AGENT_MODEL:
            raise ValueError("model must be the ElevenLabs realtime model")
        return value

    @field_validator("voice_id")
    @classmethod
    def elevenlabs_voice(cls, value):
        # Voice id ElevenLabs bersifat opaque (dibuat di akun, bukan katalog lokal);
        # validasi ketat dilakukan saat provisioning memanggil API.
        if value is not None and not str(value).strip():
            raise ValueError("voice_id must not be blank")
        return value


class RulesCollect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: bool | None = None
    phone: bool | None = None
    pax: bool | None = None


class RulesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collect: RulesCollect | None = None
    unsure: Literal["escalate", "reask"] | None = None
    human_request: Literal["transfer", "callback"] | None = None
    after_hours: Literal["answer_note", "info_only"] | None = None


class IntentsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    faq: bool | None = None
    reservation: bool | None = None
    escalation: bool | None = None


class WorkflowConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: Literal["restoran", "villa", "klinik", "retail", "kustom"] | None = None
    auto_routing: bool | None = None
    intents: IntentsConfig | None = None
    timeout_seconds: int | None = Field(default=None, ge=3, le=30)
    fallback: Literal["offer_staff", "retry"] | None = None
    closing: str | None = Field(default=None, max_length=500)


class ExemplarsConfig(BaseModel):
    """KB-03: contoh gaya menjawab milik user — ikut draft→publish dan
    membawa re-render KB saat roll-out (render_knowledge_yaml kw exemplars).

    Min satu dari id/en berisi teks; kirim `null` (seluruh objek None) untuk
    menghapus dari draft. Shape divalidasi juga di render (sumber kebenaran
    kedua, karena agent_config bisa ditulis lewat jalur lain).
    """
    model_config = ConfigDict(extra="forbid")
    id: str | None = Field(default=None, max_length=8000)
    en: str | None = Field(default=None, max_length=8000)


class PatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona_id: str | None = Field(default=None, max_length=200)  # VP-06B: slug/uuid voice_personas; null/"" = clear
    language: Literal["id", "en", "auto"] | None = None  # bahasa default agen (menentukan greeting)
    # NFX-16: register sapaan — field terpisah (sinkron ADDRESS_REGISTERS).
    address_register: Literal["kak", "netral", "profesional", "bapak_ibu"] | None = None
    persona: str | None = Field(default=None, max_length=4000)
    greeting: str | None = Field(default=None, max_length=2000)
    voice: VoiceConfig | None = None
    rules: RulesConfig | None = None
    workflow: WorkflowConfigIn | None = None
    calendar: CalendarConfigIn | None = None  # B-02: kalender per-tenant (draft)
    exemplars: ExemplarsConfig | None = None  # KB-03: contoh gaya menjawab (draft)


# ---------- data access (PostgREST, service role) -----------------------------

def _supabase_ready() -> bool:
    return bool(os.environ.get("SUPABASE_URL", "").strip())


def _sb_headers() -> dict[str, str]:
    key = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
           or os.environ.get("SUPABASE_ANON_KEY", "").strip())
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


_TENANT_COLS = ("id,name,vertical,status,agent_config,agent_config_draft,"
                "workflow_config,config_published_at,owner_id,console_agent_publications(confirmed_at,agent_id)")


def _fetch_tenant_row(tenant_id: str) -> dict[str, Any] | None:
    """Ambil satu baris tenants (kolom draft/publish) via PostgREST."""
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/tenants"
    r = httpx.get(url, params={"select": _TENANT_COLS, "id": f"eq.{tenant_id}", "limit": "1"},
                  headers=_sb_headers(), timeout=10.0)
    if r.status_code >= 400:
        return None
    rows = r.json() or []
    return rows[0] if rows else None


def _update_tenant_cols(tenant_id: str, cols: dict[str, Any]) -> bool:
    """PATCH kolom tenants (hanya draft/workflow — published lewat RPC saja)."""
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/tenants"
    r = httpx.patch(url, params={"id": f"eq.{tenant_id}"}, headers=_sb_headers(),
                    json=cols, timeout=10.0)
    return r.status_code < 300


def _begin_console_publish(tenant_id: str, attempt: str, token: str) -> dict[str, Any]:
    headers = {**_sb_headers(), "Authorization": f"Bearer {token}"}
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/rpc/begin_console_agent_publish"
    try:
        response = httpx.post(url, headers=headers, json={"p_tenant": tenant_id, "p_attempt": attempt}, timeout=10)
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Gerbang publikasi belum terjangkau.") from exc
    if response.is_success:
        return response.json()
    for reason in ("consent_required", "publish_in_progress"):
        if reason in response.text:
            raise HTTPException(409, reason)
    if "publish_not_permitted" in response.text:
        raise HTTPException(403, "Akses publikasi ditolak.")
    if response.status_code in (401, 403):
        raise HTTPException(response.status_code, "Akses publikasi ditolak.")
    raise HTTPException(503, "Draf belum dapat disiapkan untuk diterbitkan.")


def _finish_console_publish(tenant_id: str, attempt: str, agent_id: str | None) -> dict[str, Any] | None:
    from src.control_plane import db

    sql = (f"SELECT public.finish_console_agent_publish('{UUID(tenant_id)}','{UUID(attempt)}',"
           f"{db.sql_literal(agent_id)})")
    raw = db.psql_service(sql)
    return json.loads(raw) if raw else None


def _publish_identity(snapshot: dict[str, Any]) -> str | None:
    """Hand the identity snapshot to a bound realtime provider, when present.

    The open-source core ships no voice provider, so publishing without one
    simply records the local publication; ``provider_synced`` reports that.
    """
    from src.providers.registry import get_registry

    provider = get_registry().resolve_or_none("realtime")
    publish = getattr(provider, "publish_identity", None)
    if provider is None or not callable(publish):
        return None
    return publish(snapshot)


def _read_wa_status(request: Request) -> str:
    """Status WA PER-TENANT (container milik pemanggil) — bukan file global
    host yang basi & salah tenant (bug 27 Sep: readiness/integrasi abadi
    'Menunggu scan' walau WA sudah login)."""
    try:
        from src.tenant_status import wa_status_for_token

        return wa_status_for_token(get_bearer_token(request))
    except Exception:
        return "offline"


# ---------- helpers ------------------------------------------------------------

def _canonical(obj: Any) -> str:
    return json.dumps(obj or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _readiness(draft: dict, workflow: dict, wa_status: str) -> list[dict[str, Any]]:
    """Checklist siap terbit (docs/17 §7) — dihitung server."""
    voice = draft.get("voice") or {}
    rules = draft.get("rules") or {}
    items = [
        {"id": "template", "label": "Template dipilih", "done": bool(workflow.get("template"))},
        # LF-024/093: auto-routing was never read by the prompt (item removed); labels
        # say what is checked — chosen/filled, not "tested"/"verified".
        {"id": "voice", "label": "Suara dipilih", "done": bool(draft.get("voice_id") or voice.get("style"))},
        {"id": "prompt", "label": "Kepribadian agen diisi", "done": bool(draft.get("persona") or draft.get("personality"))},
        {"id": "escalation", "label": "Eskalasi disetel",
         "done": rules.get("unsure") is not None or rules.get("human_request") is not None},
        # Kontrak server hanya qr_pending|logged_in|offline — 'connected' tak
        # pernah diproduksi sehingga item ini dulu tak pernah done.
        {"id": "integration", "label": "WhatsApp terhubung", "done": wa_status == "logged_in"},
    ]
    return items


def _empty_payload(tenant_id: str | None, wa_status: str) -> dict[str, Any]:
    return {
        "tenant_id": tenant_id, "name": None, "status": None,
        "draft": {}, "published": {}, "workflow": {}, "published_at": None,
        "dirty": False, "readiness": [], "wa_status": wa_status,
    }


def _tenant_flow_of(row: dict | None) -> dict | None:
    """Alur agen yang sudah tersimpan (draf menang atas terbit), atau None."""
    src = row if isinstance(row, dict) else {}
    for key in ("agent_config_draft", "agent_config"):
        cfg = src.get(key)
        if isinstance(cfg, dict):
            flow = cfg.get("flow")
            if isinstance(flow, dict) and flow.get("needs"):
                return flow
    return None


def _knowledge_document_count(tenant_id: str) -> int | None:
    """Jumlah dokumen RAG aktual untuk tenant.

    Dashboard tidak boleh bergantung pada ``agent_config_draft.knowledge.documentCount``
    yang hanya pernah ditulis oleh wizard lama: upload RAG menyimpan ke
    ``rag_documents`` dan tidak menyentuh draft. Hitung dari sumber dokumen setiap
    kali /api/agents/me dibaca; ``None`` berarti gagal dibaca (pertahankan nilai
    draft lama sebagai fallback), angka 0 tetap menimpa cache lama.
    """
    if not _supabase_ready():
        return None
    try:
        url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/rag_documents"
        r = httpx.get(
            url,
            params={"select": "id", "tenant_id": f"eq.{tenant_id}", "limit": "1"},
            headers={**_sb_headers(), "Prefer": "count=exact"},
            timeout=5.0,
        )
        if r.status_code >= 400:
            return None
        content_range = r.headers.get("content-range", "")
        if "/" in content_range:
            total = content_range.rsplit("/", 1)[-1]
            return int(total) if total.isdigit() else None
        return len(r.json() or [])
    except Exception as e:
        print(f"[agents/me] knowledge count unavailable: {type(e).__name__}", file=sys.stderr)
        return None


def _with_knowledge_count(draft: dict[str, Any], count: int) -> dict[str, Any]:
    out = dict(draft or {})
    knowledge = out.get("knowledge")
    knowledge = dict(knowledge) if isinstance(knowledge, dict) else {}
    knowledge["documentCount"] = count
    out["knowledge"] = knowledge
    return out


def _payload_from_row(row: dict[str, Any], wa_status: str) -> dict[str, Any]:
    draft = row.get("agent_config_draft") or {}
    published = row.get("agent_config") or {}
    workflow = row.get("workflow_config") or {}
    receipt = row.get("console_agent_publications") or {}
    confirmed = receipt.get("confirmed_at") if isinstance(receipt, dict) else None
    agent_id = receipt.get("agent_id") if isinstance(receipt, dict) else None
    provider_at = confirmed if agent_id else None
    return {
        "tenant_id": row.get("id"),
        "name": row.get("name"),
        "status": row.get("status"),
        "draft": draft,
        "published": published,
        "workflow": workflow,
        "published_at": row.get("config_published_at"), "provider_published_at": provider_at,
        "dirty": _canonical(draft) != _canonical(published) or bool(
            row.get("config_published_at") and confirmed != row["config_published_at"]
        ),
        "readiness": _readiness(draft, workflow, wa_status),
        "wa_status": wa_status,
    }


def _merge_dicts(base: dict, patch: dict) -> dict:
    """Deep-merge untuk section dict (voice/rules); nilai None = hapus key."""
    out = dict(base or {})
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge_dicts(out[k], v)
        elif v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return {k: v for k, v in out.items() if v is not None}


def _validate_persona_id(raw: Any) -> str | None:
    """Normalize an opaque persona id.

    The open-source core ships no persona catalogue: a persona id is deployment
    data, accepted as-is after trimming and length validation. ``None`` clears.
    """
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    if len(value) > 120:
        raise HTTPException(status_code=422, detail="persona id is too long")
    return value


# ---------- voices catalog (INT-05) -------------------------------------------
async def _catalog_voices() -> list[dict[str, Any]]:
    """Voice catalogue from the bound TTS provider, or an empty list.

    The core binds no TTS adapter by default; deployments register a local or
    external provider and the dashboard lists whatever ``voices()`` reports.
    """
    try:
        from src.providers.registry import get_registry

        provider = get_registry().resolve_or_none("tts")
        rows = provider.voices() if provider is not None else []
    except Exception as e:  # noqa: BLE001 - the dashboard stays up without a catalogue
        print(f"[voices] provider catalogue unavailable: {e}", file=sys.stderr)
        return []
    voices: list[dict[str, Any]] = []
    for spec in rows or []:
        vid = str(getattr(spec, "id", "") or "").strip()
        if not vid:
            continue
        voices.append({
            "id": vid,
            "label": vid,
            "provider": str(getattr(provider, "name", "tts")),
            "model": DEFAULT_AGENT_MODEL,
            "default": False,
            "gender": "",
            "lang": str(getattr(spec, "language", "en") or "en"),
            "languages": [str(getattr(spec, "language", "en") or "en")],
        })
    return voices


@router.get("/api/voices")
async def list_voices(request: Request):
    voices = await _catalog_voices()
    return {"voices": voices, "count": len(voices), "source": "provider_voices"}


# ---------- call history (INT-06) ---------------------------------------------

_CALL_ID_RE = _re.compile(r"[A-Za-z0-9._-]{1,128}")


def _recordings_dir():
    from src.metrics import RECORDINGS_DIR

    return RECORDINGS_DIR


def _turns_detail(call_id: str) -> dict[str, Any]:
    """Metrik per-turn dari recordings/{call_id}_turns.jsonl (+ info file audio).

    `calls.turns` (SQLite) = INTEGER jumlah turn. DATA-PRIV: baris disaring
    allowlist metrik saat dibaca — file lama (HUM-09, sebelum DATA-PRIV)
    memuat user_text/agent_text dan tidak boleh keluar lewat API.
    """
    from pathlib import Path

    from src.metrics import turn_metrics_only

    detail: dict[str, Any] = {"turn_metrics": [], "has_recording": False}
    if not _CALL_ID_RE.fullmatch(str(call_id)):
        return detail
    jl = Path(_recordings_dir()) / f"{call_id}_turns.jsonl"
    if jl.exists():
        rows: list[dict] = []
        try:
            for line in jl.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(turn_metrics_only(json.loads(line)))
                except Exception:
                    continue
        except Exception:
            rows = []
        detail["turn_metrics"] = rows
    detail["has_recording"] = (Path(_recordings_dir()) / f"{call_id}_far.wav").exists()
    return detail


def _duration_s(started: str | None, ended: str | None) -> float | None:
    if not started or not ended:
        return None
    from datetime import datetime

    def _parse(v: str):
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except Exception:
            return None

    a, b = _parse(started), _parse(ended)
    if a is None or b is None:
        return None
    return max(0.0, round((b - a).total_seconds(), 1))


def _official_call_page(tenant_id: str, limit: int, offset: int, result: str, call_id: str | None = None):
    """Read finished calls recorded by the Meta channel call log."""
    from src.control_plane import db

    tid = str(UUID(tenant_id))
    conditions = {"all": "true", "terjawab": "answered", "tidak_terjawab": "not answered", "reservasi": "false"}
    condition = conditions[result]
    if call_id is not None:
        # call_detail has already validated the path against _CALL_ID_RE.
        condition += f" AND conversation_id = '{call_id}'"
    sql = f"""
        WITH scoped AS (
            SELECT call_id AS conversation_id, connected_at AS started_at,
                   ended_at,
                   GREATEST(0, EXTRACT(EPOCH FROM (ended_at - connected_at))::int) AS duration_seconds,
                   (ended_at IS NOT NULL) AS answered
              FROM public.meta_channel_calls
             WHERE tenant_id = '{tid}'::uuid AND ended_at IS NOT NULL
        ), filtered AS (SELECT * FROM scoped WHERE {condition}),
        page AS (
            SELECT conversation_id AS call_id, started_at, ended_at, duration_seconds AS duration_s,
                   CASE WHEN answered THEN 'terjawab' ELSE 'tidak_terjawab' END AS result,
                   NULL::text AS caller, NULL::integer AS turns, NULL::integer AS e2e_median_ms
              FROM filtered ORDER BY started_at DESC, conversation_id LIMIT {limit} OFFSET {offset}
        )
        SELECT json_build_object(
            'items', coalesce((SELECT json_agg(page ORDER BY started_at DESC, call_id) FROM page), '[]'),
            'total', (SELECT count(*) FROM filtered),
            'summary', (SELECT json_build_object('total_panggilan', count(*),
                        'terjawab', count(*) FILTER (WHERE answered))
                        FROM scoped WHERE started_at >= now() - interval '30 days')
        )
    """
    try:
        return json.loads(db.psql_service(sql))
    except (db.DatabaseError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Riwayat panggilan belum dapat dimuat.") from exc


@router.get("/api/calls")
def list_calls(request: Request, limit: int = 20, offset: int = 0,
               result: Literal["all", "reservasi", "terjawab", "tidak_terjawab"] = "all",
               source: Literal["archive", "elevenlabs"] = "archive"):
    from src import storage

    tid = _tid_or_http(request)
    limit = max(1, min(100, limit))
    offset = max(0, offset)
    if source == "elevenlabs":
        return {**_official_call_page(tid, limit, offset, result), "limit": limit, "offset": offset}
    page = storage.list_calls_page(tid, limit=limit, offset=offset, result=result)
    for it in page["items"]:
        it["duration_s"] = _duration_s(it.get("started_at"), it.get("ended_at"))
    # FUN-02: hitungan per titik masuk demo (chips dashboard)
    return {
        "items": page["items"],
        "total": page["total"],
        "limit": limit,
        "offset": offset,
        "by_entry": storage.entry_context_summary(tid),
    }


@router.get("/api/calls/{call_id}")
def call_detail(request: Request, call_id: str, source: Literal["archive", "elevenlabs", "auto"] = "archive"):
    from src import storage

    tid = _tid_or_http(request)
    if not _CALL_ID_RE.fullmatch(str(call_id)):
        raise HTTPException(status_code=404, detail="call not found")
    if source in ("elevenlabs", "auto"):
        items = _official_call_page(tid, 1, 0, "all", call_id)["items"]
        if items:
            return {**items[0], "has_reservation": None, "turn_metrics": [], "has_recording": False}
        if source == "elevenlabs":
            raise HTTPException(status_code=404, detail="call not found")
    row = storage.get_call(call_id)
    if row is None or row.get("tenant_id") != tid:
        # 404 (bukan 403) agar tenant id tidak bocor
        raise HTTPException(status_code=404, detail="call not found")
    row["duration_s"] = _duration_s(row.get("started_at"), row.get("ended_at"))
    row["has_reservation"] = storage.has_reservation(call_id, tenant_id=tid)
    row.update(_turns_detail(call_id))
    return row


# POST /api/calls/sync (backfill of `calls` rows from a per-tenant SQLite file) was
# removed with per-tenant containers. Call metrics now come from the channel call
# log (meta_channel_calls) and /api/usage.
@router.get("/api/analytics/summary")
def analytics(request: Request, range: Literal["7d", "30d"] = "7d"):
    from src import storage

    tid = _tid_or_http(request)
    if not storage.DB_PATH.exists():
        # tanpa DB lokal: kembalikan angka nol (UI tetap render)
        return {"range": range, "total_panggilan": 0, "terjawab": 0,
                "durasi_rata_rata_s": 0.0, "reservasi_dibuat": 0, "dialihkan": 0,
                "per_hari": []}
    days = int(range.rstrip("d"))
    out = storage.analytics_summary(tid, days=days)
    out["range"] = range
    return out


# ---------- integrations & settings (INT-08) -----------------------------------

class SettingsBusinessPatch(BaseModel):
    """Allowlist ketat — kolom lain (status, plan_intent, trial_ends_at) ditolak 422."""
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    # B-02: + retail/properti/logistik — taksonomi vertical = 6 use case /use-case.
    vertical: Literal["villa", "restaurant", "clinic", "sales_meeting", "retail", "properti", "logistik"] | None = None
    address: str | None = Field(default=None, max_length=500)
    # FX-05: register sapaan — field terpisah dari address (lokasi).
    # Harus sinkron dengan src/prompts/templates.py ADDRESS_REGISTERS.
    address_register: Literal["kak", "netral", "profesional", "bapak_ibu"] | None = None
    business_hours: str | None = Field(default=None, max_length=200)
    # Knowledge prototype: service labels are part of kb_basic. Additive field;
    # old clients omit it and keep working.
    services: list[str] | None = Field(default=None, max_length=50)
    # LF-011: owner email notifications (escalation / wa_disconnected / quota); missing = on.
    notify_prefs: dict[Literal["escalation", "wa_disconnected", "quota"], bool] | None = None
    # Batch 3: "Jeda agen" (calls + chats) and which chats AI Inbox may answer.
    agent_paused: bool | None = None
    inbox_reply_scope: Literal["all", "unsaved"] | None = None


def _fetch_switches(tenant_id: str, *, strict: bool = False) -> dict[str, Any]:
    """Owner switches in one tolerant read: settings keep working before migrations
    20261104091000 (notify_prefs) / 20261104110000 (pause, reply scope) land.
    strict=True raises when the row cannot be read (bridge activation fails closed)."""
    url = f"{os.environ['SUPABASE_URL'].rstrip('/')}/rest/v1/tenants"
    row: dict | None = None
    # The last select only proves the row is readable: before the migrations land the
    # switch columns do not exist and their defaults (not paused, all chats) apply.
    for select in ("notify_prefs,agent_paused,inbox_reply_scope", "notify_prefs", "id"):
        try:
            r = httpx.get(url, params={"select": select, "id": f"eq.{tenant_id}", "limit": "1"},
                          headers=_sb_headers(), timeout=10.0)
        except Exception:
            break
        if r.status_code < 400:
            row = (r.json() or [{}])[0] or {}
            break
        if r.status_code != 400:
            break  # 5xx/auth: not "column missing" — strict callers must fail closed
    if row is None:
        if strict:
            raise RuntimeError("tenant switches unavailable")
        row = {}
    prefs = row.get("notify_prefs")
    return {
        "notify_prefs": {k: bool(v) for k, v in prefs.items()} if isinstance(prefs, dict) else {},
        "agent_paused": row.get("agent_paused") is True,
        "inbox_reply_scope": "unsaved" if row.get("inbox_reply_scope") == "unsaved" else "all",
    }


def _fetch_notify_prefs(tenant_id: str) -> dict[str, bool]:
    return _fetch_switches(tenant_id)["notify_prefs"]


class CalendarConfigIn(BaseModel):
    """B-02: kalender per-tenant — disimpan ke agent_config_draft.calendar.

    Kredensial OAuth tetap platform-level (GCAL_* env); yang per-tenant hanya
    calendar_id + tz_offset. enabled tanpa calendar_id → 422 di route.
    """
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    calendar_id: str | None = Field(default=None, min_length=3, max_length=200)
    tz_offset: str | None = Field(default=None, pattern=r"^[+-]\d{2}:\d{2}$")


@router.get("/api/integrations")
def integrations(request: Request):
    wa = _read_wa_status(request)
    webhook_url = str(request.base_url).rstrip("/") + "/api/internal/events"
    # B-02: status kalender per-tenant — dari agent_config TERBITKAN (runtime
    # membaca yang terbit, bukan draft). Tanpa tenant / tanpa Supabase →
    # not_connected (jujur, tanpa crash — halaman tetap tampil).
    calendar_status: dict[str, Any] = {"status": "not_connected", "enabled": False, "calendar_id": None, "draft": None}
    try:
        tid = _tid_or_http(request)
        if _supabase_ready():
            row = _fetch_tenant_row(tid)
            if row:
                published = row.get("agent_config") if isinstance(row.get("agent_config"), dict) else {}
                draft = row.get("agent_config_draft") if isinstance(row.get("agent_config_draft"), dict) else {}
                cal_p = published.get("calendar") if isinstance(published.get("calendar"), dict) else {}
                cal_d = draft.get("calendar") if isinstance(draft.get("calendar"), dict) else None
                connected = bool(cal_p.get("enabled") and str(cal_p.get("calendar_id") or "").strip())
                calendar_status = {
                    "status": "connected" if connected else "not_connected",
                    "enabled": bool(cal_p.get("enabled")),
                    "calendar_id": cal_p.get("calendar_id"),
                    "draft": cal_d,
                }
    except HTTPException:
        pass  # user tanpa tenant — tetap not_connected
    return {
        "whatsapp": {"status": wa, "connected": wa == "logged_in"},
        "webrtc": {"enabled": True},
        "pos": {"status": "not_connected"},
        "calendar": calendar_status,
        "webhook_url": webhook_url,
    }


@router.get("/api/settings/business")
def get_settings_business(request: Request):
    tid = _tid_or_http(request)
    if not _supabase_ready():
        raise HTTPException(status_code=503, detail="SUPABASE_URL tidak diset (mode dev)")
    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    draft = row.get("agent_config_draft") or {}
    return {
        "tenant_id": row.get("id"),
        "name": row.get("name"),
        "vertical": row.get("vertical"),
        "status": row.get("status"),
        "address": draft.get("address"),
        "address_register": draft.get("address_register"),
        "business_hours": draft.get("business_hours"),
        "services": (draft.get("kb_basic") or {}).get("services", []) if isinstance(draft.get("kb_basic"), dict) else draft.get("services", []),
        **_fetch_switches(tid),
    }


@router.patch("/api/settings/business")
def patch_settings_business(request: Request, body: SettingsBusinessPatch):
    tid = _tid_or_http(request)
    if not _supabase_ready():
        raise HTTPException(status_code=503, detail="SUPABASE_URL tidak diset (mode dev)")
    if body.name is None and body.vertical is None and body.address is None \
            and body.address_register is None and body.business_hours is None and body.notify_prefs is None \
            and body.agent_paused is None and body.inbox_reply_scope is None \
            and body.services is None:
        raise HTTPException(status_code=422, detail="tidak ada field yang dikirim")

    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")

    cols: dict[str, Any] = {}
    if body.name is not None:
        cols["name"] = body.name
    if body.vertical is not None:
        cols["vertical"] = body.vertical
    if body.address is not None or body.address_register is not None or body.business_hours is not None or body.services is not None:
        draft = dict(row.get("agent_config_draft") or {})
        kb = dict(draft.get("kb_basic")) if isinstance(draft.get("kb_basic"), dict) else {}
        if body.address is not None:
            draft["address"] = body.address
        if body.address_register is not None:
            draft["address_register"] = body.address_register
        if body.business_hours is not None:
            draft["business_hours"] = body.business_hours
            kb["business_hours"] = body.business_hours
        if body.services is not None:
            kb["services"] = [str(item).strip() for item in body.services if str(item).strip()][:50]
        if kb:
            draft["kb_basic"] = kb
        cols["agent_config_draft"] = draft
    if body.notify_prefs is not None:
        cols["notify_prefs"] = {**_fetch_notify_prefs(tid), **body.notify_prefs}
    if body.agent_paused is not None:
        cols["agent_paused"] = body.agent_paused
    if body.inbox_reply_scope is not None:
        cols["inbox_reply_scope"] = body.inbox_reply_scope

    if not _update_tenant_cols(tid, cols):
        raise HTTPException(status_code=502, detail="gagal menyimpan pengaturan")

    row = _fetch_tenant_row(tid) or row
    draft = row.get("agent_config_draft") or {}
    return {
        "ok": True,
        "name": row.get("name"),
        "vertical": row.get("vertical"),
        "status": row.get("status"),
        "address": draft.get("address"),
        "address_register": draft.get("address_register"),
        "business_hours": draft.get("business_hours"),
        "services": (draft.get("kb_basic") or {}).get("services", []) if isinstance(draft.get("kb_basic"), dict) else draft.get("services", []),
        **_fetch_switches(tid),
    }


# ---------- endpoints ----------------------------------------------------------

@router.get("/api/agents/me")
def get_agent_me(request: Request):
    tid = _tid_or_http(request)
    wa = _read_wa_status(request)
    if not _supabase_ready():
        payload = _empty_payload(tid, wa)
        payload["readiness"] = _readiness({}, {}, wa)
        return payload
    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    payload = _payload_from_row(row, wa)
    if not payload["dirty"]:
        from src.booking_conversation import published_booking_enabled
        from src.plugins.registry import get_plugin_registry

        published_config = row.get("agent_config") or {}
        try:
            payload["dirty"] = published_booking_enabled(published_config) != get_plugin_registry().is_enabled("booking")
        except Exception:  # noqa: BLE001 - draft status must not break the read
            logging.getLogger(__name__).warning("Booking draft status could not be read.")
    count = _knowledge_document_count(tid)
    if count is not None:
        payload["draft"] = _with_knowledge_count(payload.get("draft") or {}, count)
    return payload


@router.patch("/api/agents/me/config")
def patch_agent_config(request: Request, body: PatchBody):
    # VP-06B: persona_id dihitung section bila dikirim eksplisit — termasuk
    # {"persona_id": null} yang berarti clear (bedakan dari "tidak dikirim").
    persona_id_sent = "persona_id" in body.model_fields_set
    exemplars_sent = "exemplars" in body.model_fields_set
    if body.persona is None and body.greeting is None and body.voice is None \
            and body.rules is None and body.workflow is None and body.calendar is None \
            and body.exemplars is None and body.language is None \
            and body.address_register is None \
            and not persona_id_sent and not exemplars_sent:
        raise HTTPException(status_code=422, detail="tidak ada section yang dikirim")
    tid = _tid_or_http(request)
    if not _supabase_ready():
        raise HTTPException(status_code=503, detail="SUPABASE_URL tidak diset (mode dev)")

    row = _fetch_tenant_row(tid)
    if row is None:
        raise HTTPException(status_code=404, detail="tenant not found")

    cols: dict[str, Any] = {}
    if any(getattr(body, s) is not None for s in _AGENT_CONFIG_SECTIONS) \
            or body.calendar is not None or body.exemplars is not None \
            or body.language is not None or body.address_register is not None \
            or persona_id_sent or exemplars_sent:
        draft = dict(row.get("agent_config_draft") or {})
        if persona_id_sent:
            pid = _validate_persona_id(body.persona_id)
            if pid:
                draft["persona_id"] = pid
            else:
                draft.pop("persona_id", None)
        if body.persona is not None:
            draft["persona"] = body.persona
        if body.language is not None:
            draft["language"] = body.language
        if body.address_register is not None:
            draft["address_register"] = body.address_register
        if body.greeting is not None:
            draft["greeting"] = body.greeting
        if body.voice is not None:
            patch = body.voice.model_dump(exclude_none=True)
            voice = _merge_dicts(draft.get("voice") or {}, patch)
            for key in ("speed", "volume", "pitch", "emotion", "fallback_voice_id",
                        "fallback_provider", "fallback_model", "language_boost"):
                voice.pop(key, None)
            voice.update(provider="elevenlabs", model=DEFAULT_AGENT_MODEL)
            draft["voice"] = voice
            if patch.get("voice_id"):
                draft["voice_id"] = patch["voice_id"]
        if body.rules is not None:
            patch = body.rules.model_dump(exclude_none=True)
            draft["rules"] = _merge_dicts(draft.get("rules") or {}, patch)
        if body.calendar is not None:
            # B-02: kalender per-tenant. enabled tanpa calendar_id → 422;
            # disabled → simpan apa adanya (state off tetap tercatat).
            cal = body.calendar.model_dump(exclude_none=True)
            if cal.get("enabled") and not str(cal.get("calendar_id") or "").strip():
                raise HTTPException(status_code=422, detail="calendar_id wajib saat enabled")
            draft["calendar"] = cal
        if exemplars_sent:
            # KB-03: exemplars milik user — null (dikirim eksplisit) = hapus;
            # objek = simpan apa adanya (validasi shape penuh ada di render KB-02,
            # tapi beri 422 awal bila dua-duanya kosong agar tak jadi draft mati).
            if body.exemplars is None:
                draft.pop("exemplars", None)
            else:
                ex = body.exemplars.model_dump()
                if not (str(ex.get("id") or "").strip() or str(ex.get("en") or "").strip()):
                    raise HTTPException(status_code=422, detail="exemplars butuh minimal satu dari id/en berisi teks")
                draft["exemplars"] = ex
        cols["agent_config_draft"] = draft
    if body.workflow is not None:
        # D-19 §4.2: setelah tenant punya Alur agen, perilaku agen HANYA diubah
        # lewat Alur agen. Menerima tulisan kedua akan membuat dua sumber
        # instruksi yang saling bertentangan (temuan audit 17 Nov 2026).
        if _tenant_flow_of(row) is not None:
            raise HTTPException(
                status_code=409,
                detail="Alur agen tenant ini sudah aktif. Perubahan perilaku agen "
                       "dilakukan di Alur agen (/agents/alur), bukan di sini.",
            )
        wf_patch = body.workflow.model_dump(exclude_none=True)
        cols["workflow_config"] = _merge_dicts(row.get("workflow_config") or {}, wf_patch)

    if not _update_tenant_cols(tid, cols):
        raise HTTPException(status_code=502, detail="gagal menyimpan draft")

    row = _fetch_tenant_row(tid) or row
    return {"ok": True, **{k: _payload_from_row(row, _read_wa_status(request))[k] for k in
                           ("draft", "workflow", "published", "dirty", "readiness", "published_at")}}


@router.post("/api/agents/me/publish")
async def publish_agent(request: Request):
    from src.providers.base import ProviderError
    from starlette.concurrency import run_in_threadpool

    tid = _tid_or_http(request)
    token = get_bearer_token(request)
    if not token:
        raise HTTPException(401, "missing bearer token")
    if not _supabase_ready():
        raise HTTPException(503, "Penyimpanan agen belum terhubung.")
    attempt = str(uuid4())
    snapshot = await run_in_threadpool(_begin_console_publish, tid, attempt, token)
    try:
        async with asyncio.timeout(90):
            agent_id = await run_in_threadpool(_publish_identity, snapshot)
    except Exception as exc:
        try:
            await run_in_threadpool(_finish_console_publish, tid, attempt, None)
        except Exception:
            logging.getLogger(__name__).exception("Failed to release console publication claim")
        if isinstance(exc, (ValueError, ProviderError)):
            raise HTTPException(422, "Periksa pengaturan identitas dan suara agen.") from exc
        raise HTTPException(503, "Publikasi belum dapat dikonfirmasi. Draf tersimpan dan dapat dicoba lagi.") from exc
    try:
        # The open-source core ships no realtime provider, so `_publish_identity`
        # returns None. Posting NULL to `finish_console_agent_publish` only
        # releases the claim and publishes nothing, which used to make a
        # provider-less install unable to publish at all. Promote the captured
        # draft with a local marker instead; `provider_synced` stays false.
        publication_ref = agent_id or "local"
        receipt = await run_in_threadpool(_finish_console_publish, tid, attempt, publication_ref)
        if not receipt or not receipt.get("published_at"):
            raise ValueError("empty publication receipt")
    except Exception as exc:
        raise HTTPException(503, "Layanan suara menerima perubahan; konfirmasi penyimpanan belum selesai. Muat ulang sebelum mencoba lagi.") from exc
    return {"ok": True, **receipt, "provider_synced": agent_id is not None, "agent_id": agent_id,
            "published": snapshot["agent_config"]}


# ---------- DEMO-TRACK admin: traffic & demo analytics (C-ADMIN) ---------------
# Read-only admin endpoints. Guard = _require_admin (pola /api/admin/tts, /api/admin/personas).
# Data anonim dari src.storage (demo_sessions/demo_events/demo_page_views). Fail terbuka
# untuk halaman tanpa data (DB belum ada → nol/kosong), jujur 500 bila query error (pola existing).


def _demo_db_ready() -> bool:
    from src import storage

    return storage.DB_PATH.exists()


def _demo_empty_summary(days: int) -> dict:
    return {
        "days": days,
        "start_date": None,
        "end_date": None,
        "total_sessions": 0,
        "completed": 0,
        "active": 0,
        "errors": 0,
        "avg_turns": 0.0,
        "avg_duration": 0.0,
        "by_context": {},
        "by_device": {},
        "funnel": {"pv_total": 0, "pv_sessions": 0, "demo_started": 0, "demo_30s": 0, "pct_demo": 0.0},
    }


def _demo_valid_date(v: str | None) -> str | None:
    """Validasi ringan YYYY-MM-DD (dipakai utk filter tanggal & nama file CSV)."""
    v = (v or "").strip()
    if not v:
        return None
    try:
        _datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        return None
    return v


def _demo_summary_payload(days: int, status: str | None = None, ctx: str | None = None,
                          device: str | None = None, q: str | None = None) -> dict:
    from src import storage

    if not _demo_db_ready():
        return {"summary": _demo_empty_summary(days), "funnel_daily": [], "top_pages": []}
    try:
        return {
            "summary": storage.demo_traffic_summary(days, status=status, ctx=ctx, device=device, q=q),
            "funnel_daily": storage.demo_funnel_daily(days, status=status, ctx=ctx, device=device, q=q),
            "top_pages": storage.demo_top_pages(days),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"gagal membaca data demo: {e}")


@router.get("/api/admin/demo/traffic", dependencies=[Depends(_require_admin)])
def demo_traffic(request: Request, days: int = 7, status: str | None = None,
                 ctx: str | None = None, device: str | None = None, q: str | None = None):
    """Ringkasan traffic demo: summary + funnel harian + halaman teratas.

    UI-A14: periode kalender WIB + SATU predicate (status/ctx/device/q)
    identik summary/chart/table/sessions/CSV. `pct_demo` = rasio percobaan
    demo atas pageview session_keys (BUKAN konversi signup; dapat >100%).
    """
    days = 30 if int(days) == 30 else 7
    return _demo_summary_payload(days, status=(status or "").strip() or None,
                                 ctx=(ctx or "").strip() or None,
                                 device=(device or "").strip() or None,
                                 q=(q or "").strip() or None)


@router.get("/api/admin/demo/sessions", dependencies=[Depends(_require_admin)])
def demo_sessions(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    date_from: str | None = None,
    date_to: str | None = None,
    status: str | None = None,
    days: int | None = None,
    ctx: str | None = None,
    device: str | None = None,
    q: str | None = None,
):
    """Daftar sesi demo + total (utk pagination). Filter opsional.

    UI-A14: `days` (7|30) dihormati bila date_from/date_to kosong (default
    periode WIB yang sama dengan summary); predicate identik dengan count/CSV.
    """
    from src import storage

    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    if not _demo_db_ready():
        return {"rows": [], "total": 0, "limit": limit, "offset": offset}
    try:
        page = storage.list_demo_sessions(
            limit=limit,
            offset=offset,
            date_from=_demo_valid_date(date_from),
            date_to=_demo_valid_date(date_to),
            status=(status or "").strip() or None,
            days=(30 if int(days) == 30 else 7) if days is not None else None,
            ctx=(ctx or "").strip() or None,
            device=(device or "").strip() or None,
            q=(q or "").strip() or None,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"gagal membaca sesi demo: {e}")
    page["limit"] = limit
    page["offset"] = offset
    return page


async def _require_demo_history_admin(request: Request, authorization: str | None = Header(None)):
    # No unauthenticated local bypass for durable conversation contents.
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="admin bearer token required")
    if not os.environ.get("SUPABASE_URL"):
        raise HTTPException(status_code=503, detail="admin authentication unavailable")
    return await _require_admin(request, authorization)


@router.get("/api/admin/demo/sessions/{session_id}", dependencies=[Depends(_require_demo_history_admin)])
def demo_session_detail_endpoint(request: Request, session_id: str):
    """Detail satu sesi + timeline events (transcript ringkas dari event detail)."""
    from src import storage

    if not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(session_id)):
        raise HTTPException(status_code=404, detail="session not found")
    if not _demo_db_ready():
        raise HTTPException(status_code=404, detail="session not found")
    try:
        detail = storage.demo_session_detail(session_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"gagal membaca detail sesi: {e}")
    if not detail.get("session"):
        raise HTTPException(status_code=404, detail="session not found")
    from src.storage.demo_transcripts import read
    detail["transcript"] = read(session_id)
    with storage._conn() as c:
        metric = c.execute('SELECT * FROM demo_call_metrics WHERE session_id=?', (session_id,)).fetchone()
    detail['call_metrics'] = dict(metric) if metric else None
    return JSONResponse(detail, headers={"Cache-Control": "no-store"})


# D-24: /api/admin/demo/prewarm-greeting (cache frasa Omni) DIHAPUS. Sapaan demo
# adalah `first_message` milik ElevenLabs agent, tidak ada audio lokal untuk
# dihangatkan di control plane.


@router.get("/api/admin/demo/sessions/{session_id}/transcript.json", dependencies=[Depends(_require_demo_history_admin)])
def demo_transcript_export(request: Request, session_id: str):
    if not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session_id):
        raise HTTPException(status_code=404, detail="session not found")
    from src import storage
    from src.storage.demo_transcripts import read
    if not storage.demo_session_detail(session_id).get("session"):
        raise HTTPException(status_code=404, detail="session not found")
    return JSONResponse(read(session_id), headers={"Cache-Control": "no-store",
        "Content-Disposition": f'attachment; filename="demo-{session_id}.json"'})


@router.get("/api/admin/demo/export.csv", dependencies=[Depends(_require_admin)])
def demo_export_csv(request: Request, days: int = 7, date_from: str | None = None,
                    date_to: str | None = None, status: str | None = None,
                    ctx: str | None = None, device: str | None = None,
                    q: str | None = None):
    """CSV ringkas sesi demo (satu baris per sesi) — file diunduh admin.

    UI-A14: predicate SAMA dengan list/count (periode WIB + filter); cap
    eksplisit 10.000 + baris notice `# truncated:` + header X-Export-* —
    tidak ada silent truncation.
    """
    from src import storage

    days = 30 if int(days) == 30 else 7
    data: dict = {"rows": [], "total": 0, "truncated": False}
    if _demo_db_ready():
        try:
            data = storage.demo_export_rows(
                days,
                date_from=_demo_valid_date(date_from),
                date_to=_demo_valid_date(date_to),
                status=(status or "").strip() or None,
                ctx=(ctx or "").strip() or None,
                device=(device or "").strip() or None,
                q=(q or "").strip() or None,
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"gagal menyiapkan ekspor: {e}")
    rows: list[dict] = data.get("rows", [])

    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["id", "started_at", "context", "device", "turns", "duration_sec", "status"])
    for r in rows:
        w.writerow([
            r.get("id"),
            r.get("started_at"),
            r.get("context") or "",
            r.get("device_class") or "",
            r.get("turn_count") if r.get("turn_count") is not None else 0,
            r.get("duration_sec") if r.get("duration_sec") is not None else "",
            r.get("status") or "",
        ])
    if data.get("truncated"):
        w.writerow([f"# truncated: exported {len(rows)} of {data.get('total', 0)} matching rows "
                    f"— narrow filters (days/status/ctx/device/q)"])
    filename = f"demo-sessions-{_datetime.now().strftime('%Y-%m-%d')}.csv"
    return Response(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "X-Export-Total-Matching": str(data.get("total", 0)),
                 "X-Exported-Rows": str(len(rows)),
                 "X-Export-Truncated": "true" if data.get("truncated") else "false"},
    )
