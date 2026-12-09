"""Pipeline runtime stateless D-24: webhook → adapter → usage gate → ElevenLabs.

Tidak ada container per-tenant, tidak ada `tenant_bridge`, tidak ada Docker/SSH,
tidak ada QR/Playwright, dan tidak ada jalur Qwen. Satu proses control plane
memproses event masuk secara sinkron di request webhook:

1. :mod:`src.meta_events` memverifikasi payload lewat adapter kanal.
2. Adapter menormalkan event (`ChannelInboundEvent`).
3. Pesan **selalu** disimpan ke Human Inbox (Supabase) sebelum AI diputuskan.
4. :func:`src.channels.gate.preflight` menentukan AI boleh jalan atau tidak
   (usage habis → ``ai_paused_usage_limit``; ledger mati → fail-closed).
5. Balasan/panggilan diserahkan ke :mod:`src.meta_voice` (seam ElevenLabs).
6. Balasan chat mencatat 1 unit usage dengan id pesan masuk sebagai kunci idempotensi.

Fungsi `managed`/`writer` dipertahankan sebagai kompatibilitas baca untuk modul
lain (tiket/promise): sistem sekarang 100% official.

Split layout (``src/meta_runtime_parts/``), loaded in this order by
``src/_source_parts.py``:

  contracts  the EventOutcome payload and the module logger
  identity   conversation identity, usage-handoff reasons, read compat helpers
  inbox      inbound storage, handoff and chat access checks
  dispatch   channel binding, delivery window and reply dispatch
  calls      missed-call ticket and the usage-lease check for call events
  events     ``process_event`` and the audio/STT capability checks
  batch      ``process_events``, the idle boot task and ``__all__``

This module is a monkeypatch seam: tests and route code patch ``_binding``,
``get_adapter``, ``_chat_access_denial``, ``_stt_available`` and
``orchestrator_handles_audio`` on this path. The parts are executed into this
module's namespace, not imported as submodules, so every call site keeps reading
the patched name and ``from src.meta_runtime import ...`` stays unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "meta_runtime_parts",
    (
        "contracts",
        "identity",
        "inbox",
        "dispatch",
        "calls",
        "events",
        "batch",
    ),
)

del load_parts
