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

Split layout (``src/parts/ticket_wa/``), imported in this order:

  drafting    spoken date/time normalisation and the reviewed message draft
  hours       tenant business-hours state (fail-closed)
  recipients  server-side recipient identity and the staff-facing view
  sender      channel seam, sender worker loop and actor fence

Every name the parts define is re-exported here unchanged, so
``from src.ticket_wa import ...`` and ``dir()`` keep working unchanged.
"""
from __future__ import annotations

# drafting
from src.parts.ticket_wa.drafting import (
    MAX_MESSAGE_LEN,
    _BULAN,
    _HARI,
    _MONTHS_EN,
    _NUM_WORDS,
    _RELATIVE_DAYS,
    _TZ_LABEL,
    _U,
    _UNIT,
    _WEEKDAYS_EN,
    _anchor,
    _slot_str,
    _words_to_digits,
    agent_tz,
    build_draft,
    customer_name,
    date_passed,
    human_date,
    normalize_time,
    resolve_request_date,
    slots_for_hours_check,
)

# hours
from src.parts.ticket_wa.hours import _load_business_hours, detect_hours_state, detect_outside_hours

# recipients
from src.parts.ticket_wa.recipients import _verified_conversation, recipient_view, resolve_recipient

# sender
from src.parts.ticket_wa.sender import (
    ChannelSendUnavailable,
    _actor_dispatch_state,
    _process_pending_intents_locked,
    _sender_tick_lock,
    _whatsapp_binding,
    process_pending_intents,
    send_via_channel,
    ticket_sender_enabled,
)

__all__ = [
    "ChannelSendUnavailable",
    "MAX_MESSAGE_LEN",
    "_BULAN",
    "_HARI",
    "_MONTHS_EN",
    "_NUM_WORDS",
    "_RELATIVE_DAYS",
    "_TZ_LABEL",
    "_U",
    "_UNIT",
    "_WEEKDAYS_EN",
    "_actor_dispatch_state",
    "_anchor",
    "_load_business_hours",
    "_process_pending_intents_locked",
    "_sender_tick_lock",
    "_slot_str",
    "_verified_conversation",
    "_whatsapp_binding",
    "_words_to_digits",
    "agent_tz",
    "build_draft",
    "customer_name",
    "date_passed",
    "detect_hours_state",
    "detect_outside_hours",
    "human_date",
    "normalize_time",
    "process_pending_intents",
    "recipient_view",
    "resolve_recipient",
    "resolve_request_date",
    "send_via_channel",
    "slots_for_hours_check",
    "ticket_sender_enabled",
]
