"""Callback Cloud API Meta + status kanal resmi untuk owner (stateless D-24).

Tidak ada lagi endpoint jembatan container (`/internal/tenant/*`), tidak ada
kontrol cutover QR (`start-validation`/`promote`/`restore-qr`), dan tidak ada
rekonsiliasi dual-writer. Satu webhook terverifikasi, satu status kanal, satu
katalog kanal, dan satu daftar pekerjaan staf yang menunggu.

Split layout (``src/unified_server_meta_routes_parts/``), loaded in this order
by ``src/_source_parts.py``:

  common   router, auth helpers, webhook URL/secret resolution, Graph transport
  byo      BYO credential save/verify and the structured setup report endpoints
  panel    provider/channel status panel and the Meta webhook callback

This module is a monkeypatch seam: tests patch ``_owner``, ``_graph_transport``,
``meta_channel`` and ``meta_webhook_tokens`` on this path. The parts are
executed into this module's namespace, not imported as submodules, so
``from src.unified_server_meta_routes import ...``, every patched name and the
route registration order stay unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "unified_server_meta_routes_parts",
    ("common", "byo", "panel"),
)

del load_parts
