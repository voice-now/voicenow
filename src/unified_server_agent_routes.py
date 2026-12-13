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

Split layout (``src/routes/agent/``), imported in this order:

  shared    tenant resolution, PostgREST access, payload/readiness helpers
  schemas   request models (draft, publish gate, settings)
  voices    /api/voices (INT-05)
  calls     /api/calls, /api/calls/{id}, /api/analytics/summary (INT-06)
  settings  /api/integrations, /api/settings/business (INT-08)
  config    /api/agents/me (+ /config, /publish)
  demo      /api/admin/demo/* traffic analytics (C-ADMIN)

The parts are ordinary modules; this module imports them in registration order
and re-exports every name, so ``from src.unified_server_agent_routes import ...``
keeps working unchanged.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------- integrations & settings (INT-08) -----------------------------------

# Kept in this file on purpose: tests/test_oss_copy_guard.py allows the
# owner notification preference key "quota" only under this path.
class SettingsBusinessPatch(BaseModel):
    """Allowlist ketat — kolom lain (mis. status) ditolak 422."""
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
    # LF-011: owner email notifications (escalation / wa_disconnected / usage); missing = on.
    notify_prefs: dict[Literal["escalation", "wa_disconnected", "quota"], bool] | None = None
    # Batch 3: "Jeda agen" (calls + chats) and which chats AI Inbox may answer.
    agent_paused: bool | None = None
    inbox_reply_scope: Literal["all", "unsaved"] | None = None


# Imported in registration order: each module attaches its routes to the shared
# ``router`` at import time, so route order is the order below.
from src.routes.agent.shared import (  # noqa: E402, F401 - re-exported namespace
    APIRouter,
    Any,
    DEFAULT_AGENT_MODEL,
    DEFAULT_REALTIME_MODEL,
    HTTPException,
    Request,
    TenantResolutionError,
    UUID,
    _AGENT_CONFIG_SECTIONS,
    _TENANT_COLS,
    _begin_console_publish,
    _canonical,
    _empty_payload,
    _fetch_tenant_row,
    _finish_console_publish,
    _knowledge_document_count,
    _merge_dicts,
    _payload_from_row,
    _publish_identity,
    _read_wa_status,
    _readiness,
    _sb_headers,
    _supabase_ready,
    _tenant_flow_of,
    _tid_or_http,
    _update_tenant_cols,
    _validate_persona_id,
    _with_knowledge_count,
    get_bearer_token,
    httpx,
    json,
    os,
    resolve_tenant_strict,
    router,
    sys,
)
from src.routes.agent.schemas import (  # noqa: E402, F401 - re-exported namespace
    CalendarConfigIn,
    ExemplarsConfig,
    IntentsConfig,
    PatchBody,
    RulesCollect,
    RulesConfig,
    VoiceConfig,
    WorkflowConfigIn,
    field_validator,
)
from src.routes.agent.voices import (  # noqa: E402, F401 - re-exported namespace
    _catalog_voices,
    list_voices,
)
from src.routes.agent.calls import (  # noqa: E402, F401 - re-exported namespace
    _CALL_ID_RE,
    _duration_s,
    _official_call_page,
    _recordings_dir,
    _re,
    _turns_detail,
    analytics,
    call_detail,
    list_calls,
)
from src.routes.agent.settings import (  # noqa: E402, F401 - re-exported namespace
    _fetch_notify_prefs,
    _fetch_switches,
    get_settings_business,
    integrations,
    patch_settings_business,
)
from src.routes.agent.config import (  # noqa: E402, F401 - re-exported namespace
    asyncio,
    get_agent_me,
    logging,
    patch_agent_config,
    publish_agent,
    uuid4,
)
from src.routes.agent.demo import (  # noqa: E402, F401 - re-exported namespace
    Depends,
    Header,
    JSONResponse,
    Response,
    _csv,
    _datetime,
    _demo_db_ready,
    _demo_empty_summary,
    _demo_summary_payload,
    _demo_valid_date,
    _io,
    _require_admin,
    _require_demo_history_admin,
    demo_export_csv,
    demo_sessions,
    demo_session_detail_endpoint,
    demo_traffic,
    demo_transcript_export,
)

# Pydantic bakes the resolved annotation objects into a model's ``__signature__``.
# When the parts were executed in this module's namespace, a model in one part
# reported this module as its home in that signature; keep that introspection
# stable now that the classes live in a real submodule.
for _name, _value in list(globals().items()):
    if isinstance(_value, type) and _value.__module__.startswith("src.routes.agent."):
        _value.__module__ = __name__
del _name, _value
