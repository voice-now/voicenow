"""Penjadwal otomasi di container tenant (D-19 §4, K18).

Menyambungkan pemicu nyata ke mesin:

| Pemicu | Titik panggil |
|---|---|
| `call_ended` | akhir panggilan (`handle_call_ended`) |
| `call_dropped` | pelanggan menutup sebelum selesai |
| `request_new` / `request_confirmed` / `request_done` | saat permintaan dicatat/diubah |
| `agent` | dipanggil Alur agen setelah tindak lanjut kebutuhan |

Prinsip yang dipegang di sini:

- **Fail-closed.** Snapshot otomasi tidak terbaca → tidak ada yang dijalankan.
- **Tidak pernah melempar.** Otomasi adalah efek samping; kegagalannya tidak boleh
  membuat panggilan atau pencatatan permintaan gagal.
- **Idempotensi per kejadian.** `trigger_ref` (id panggilan/permintaan + penanda)
  diteruskan ke control plane, yang menolak baris ganda; mesin juga menolak
  eksekusi berulang dalam proses ini.
- **Satu tempat untuk pengaman D-C.** Hitungan pemakaian datang dari snapshot
  (control plane), jadi batas harian berlaku lintas restart container.

Split layout (``parts/scheduler``), loaded in this order by
``src/_source_parts.py``:

  settings   clock, trigger payload, seen-set idempotency and the operator switch
  runner     match active automations to a trigger, run them and report
  triggers   call ended/dropped, request events and the agent handoff
  resume     restart-safe resume of waiting and deferred runs
  optout     inbound BERHENTI/STOP and MULAI/START handling

This module is a monkeypatch seam: callers and tests swap ``handle``,
``TriggerInput``, the engine module and the clock on this path. The parts
are executed into this module's namespace, not imported as submodules, so
every call site, ``from ... import`` and ``dir()`` stay unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/scheduler",
    (
        "settings",
        "runner",
        "triggers",
        "resume",
        "optout",
    ),
)

del load_parts
