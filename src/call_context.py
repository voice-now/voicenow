"""Konteks per-call (C2 VOICE-REFACTOR-20261107, F9).

ContextVar identitas panggilan kini milik modul netral — sebelumnya
didefinisikan di `src/orchestrator.py` dan diimpor balik oleh tools/booking/
ticket/webrtc_bridge/pipeline/storage-kb (coupling dua arah). Orchestrator
menyimpan re-export alias untuk caller lama; migrasi penuh caller dilakukan
pada commit ini, alias dipertahankan untuk API kompatibilitas yang masih
dipakai test/eval eksternal (akhir shim: dicatat di runs/VOICE-REFACTOR-20261107).
"""

from __future__ import annotations

from contextvars import ContextVar

call_id_var: ContextVar[str] = ContextVar("call_id", default="unknown")
tenant_id_var: ContextVar[str] = ContextVar("tenant_id", default="unknown")
