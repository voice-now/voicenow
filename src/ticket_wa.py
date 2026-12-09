"""N02 — tiket → keputusan staf → pesan WhatsApp tenant (drafting + sender).

Kontrak lengkap: runs/N02-TICKET-WHATSAPP/contracts.md.

- `build_draft` — teks pesan dibangun server-side dari slot tiket, staf
  meninjau/mengedit sebelum kirim. Booking negatif (di luar jam buka / field
  kurang) TETAP meminta klarifikasi — tidak pernah menyatakan tersedia/final.
- `resolve_recipient` — penerima HANYA dari `calls.caller` milik call_id
  (server-side); nomor dari klien/staf tidak pernah jadi penerima.
- `send_via_channel` / `process_pending_intents` — pengiriman lewat **seam kanal**
  (:mod:`src.channels.whatsapp_meta`), bukan sesi WhatsApp Web/container. Flag
  `WA_TICKET_SENDER` default OFF. `unknown` tidak pernah di-resend otomatis; crash di
  tengah kirim dibiarkan unknown untuk rekonsiliasi staf.

D-24 (28 November 2026): `src.wa_client`, `tenant_bridge`, dan sesi WA-Web per container
dihapus. Tiket tetap hidup; hanya **transport** yang berubah. Bila modul kanal belum
tersedia (Wave 2), pengiriman gagal dengan :class:`ChannelSendUnavailable` yang
bertipe — bukan import mati dan bukan klaim terkirim.

Split layout (``src/parts/ticket_wa/``), loaded in this order by
``src/_source_parts.py``:

  drafting    spoken date/time normalisation and the reviewed message draft
  hours       tenant business-hours state (fail-closed)
  recipients  server-side recipient identity and the staff-facing view
  sender      channel seam, sender worker loop and actor fence

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.ticket_wa import ...``, ``dir()`` and every
monkeypatched name on this path keep working unchanged.
"""
from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/ticket_wa",
    ("drafting", "hours", "recipients", "sender"),
)

del load_parts
