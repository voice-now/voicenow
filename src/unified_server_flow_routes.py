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

Split layout (``src/routes/flow/``), loaded in this order by
``src/_source_parts.py``:

  common       transport, tenant context, automation-webhook settings
  views        flow/automation views and the shared checks
  schemas      request bodies
  flow         /api/agents/me/flow*, /api/onboarding/template
  automations  /api/automations*

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.unified_server_flow_routes import ...`` and every
monkeypatched name on this path keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "routes/flow",
    ("common", "views", "schemas", "flow", "automations"),
)

del load_parts
