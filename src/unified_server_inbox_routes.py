"""Human Inbox stateless (Supabase + Meta Cloud API).

Kontrak HTTP luar dipertahankan semirip mungkin dengan versi container: daftar
percakapan, riwayat pesan, balas staf, ambil alih / kembalikan ke AI, saklar AI
per percakapan, consent, dan status. Yang **dihapus**: binding `wa_identity`
(DOM/Playwright), proxy ke container tenant, rekonsiliasi dual-writer, dan
antrean SQLite lokal.

Semua query diskalakan per tenant dan setiap balasan staf melewati
:func:`src.inbox_wa.send_staff_reply` (adapter WhatsApp resmi + jendela 24 jam).

Split layout (``src/routes/inbox/``), loaded in this order by
``src/_source_parts.py``:

  common         identity/scope seams, channel + readiness guards
  consent        /consent, /consent/revoke, /consent/revocation-state
  status         /status, /capabilities
  conversations  /conversations, /messages
  controls       mode/reply/ai-switch/channels/state/assign/reconcile

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.unified_server_inbox_routes import ...`` and every
monkeypatched name on this path keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "routes/inbox",
    ("common", "consent", "status", "conversations", "controls"),
)

del load_parts
