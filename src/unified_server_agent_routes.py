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

Split layout (``src/routes/agent/``), one file per resource, loaded in this
order by ``src/_source_parts.py``:

  shared    tenant resolution, PostgREST access, payload/readiness helpers
  schemas   request models (draft, publish gate, settings)
  voices    /api/voices (INT-05)
  calls     /api/calls, /api/calls/{id}, /api/analytics/summary (INT-06)
  settings  /api/integrations, /api/settings/business (INT-08)
  config    /api/agents/me (+ /config, /publish)
  demo      /api/admin/demo/* traffic analytics (C-ADMIN)

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.unified_server_agent_routes import ...`` and every
monkeypatched name on this path keep working unchanged.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src._source_parts import load_parts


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


load_parts(
    globals(),
    __file__,
    "routes/agent",
    ("shared", "schemas", "voices", "calls", "settings", "config", "demo"),
)

del load_parts
