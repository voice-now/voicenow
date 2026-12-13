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

Split layout (``src/routes/flow/``), imported in this order:

  common       transport, tenant context, automation-webhook settings
  views        flow/automation views and the shared checks
  schemas      request bodies
  flow         /api/agents/me/flow*, /api/onboarding/template
  automations  /api/automations*

The parts are ordinary modules; this module imports them in registration order
and re-exports every name, so it stays the single public namespace.  Handlers
that must honour a monkeypatch made here read the name from this module at call
time (``import src.unified_server_flow_routes as _facade``), which keeps the
patch seams working while the code itself lives in a real module.
"""

from __future__ import annotations

# Imported in registration order: each module attaches its routes to the shared
# ``router`` at import time, so route order is the order below.
from src.routes.flow.common import (  # noqa: F401 - re-exported namespace
    APIRouter,
    BaseModel,
    HTTPException,
    Request,
    SecretStr,
    WebhookSigningKey,
    _AUTOMATION_COLS,
    _TENANT_COLS,
    _delete,
    _headers,
    _hours_ready,
    _insert,
    _patch_tenant,
    _rest,
    _select,
    _tenant_context,
    _tenant_row,
    _tid,
    _update,
    _webhook_configured,
    _webhook_owner,
    httpx,
    os,
    router,
    save_webhook_settings,
    webhook_settings,
)
from src.routes.flow.views import (  # noqa: F401 - re-exported namespace
    Any,
    _automation_view,
    _automations,
    _draft_flow,
    _flow_checks,
    _published_flow,
    _run_counts,
    datetime,
    flow_schema,
    timedelta,
    timezone,
)
from src.routes.flow.schemas import (  # noqa: F401 - re-exported namespace
    ApplyTemplateRequest,
    AutomationCreate,
    AutomationPatch,
    ConfigDict,
    DryRunRequest,
    Field,
    FlowMigrate,
    FlowPatch,
    FlowPreview,
    FlowTest,
    OnboardingTemplateRequest,
    UUID,
)
from src.routes.flow.flow import (  # noqa: F401 - re-exported namespace
    JSONResponse,
    MigrationError,
    MigrationResult,
    _apply_template,
    _config,
    _convert_flow,
    _edit_flow,
    _GRAPH_KEYS,
    _graph_view,
    _hours_from_kb,
    _install_agent_template,
    _migration_preview,
    _save_flow_graph,
    _save_flow_without_presets,
    _services_from_kb,
    _stored_graph,
    _vertical_label,
    apply_onboarding_template,
    apply_template,
    flow_render,
    flow_trace,
    get_catalog,
    get_flow,
    graph_error_paths,
    json,
    migrate_document,
    migrate_flow,
    number_digits,
    patch_flow,
    preview_flow,
    re,
    test_flow,
    uuid4,
    validate_graph,
)
from src.routes.flow.automations import (  # noqa: F401 - re-exported namespace
    _hours_open,
    _sample_variables,
    activate_automation,
    create_automation,
    deactivate_automation,
    delete_automation,
    dry_run_automation,
    get_automation,
    list_automations,
    list_templates,
    patch_automation,
)

from src.tenant_scope import (  # noqa: F401 - re-exported namespace
    TenantResolutionError,
    resolve_tenant_strict,
)
