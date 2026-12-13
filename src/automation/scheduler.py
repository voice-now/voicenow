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

Split layout (``parts/scheduler``), imported in this order:

  settings   clock, trigger payload, seen-set idempotency and the operator switch
  runner     match active automations to a trigger, run them and report
  triggers   call ended/dropped, request events and the agent handoff
  resume     restart-safe resume of waiting and deferred runs
  optout     inbound BERHENTI/STOP and MULAI/START handling

This module is a monkeypatch seam: callers and tests swap ``handle``,
``TriggerInput``, the engine module and the clock on this path. The parts are
ordinary modules; this module imports them in order and re-exports every name.
A call site that must honour a patch made here reads the name from this module
at call time (``import src.automation.scheduler as _facade``), which keeps the
seams working while the code itself lives in a real module.
"""

from __future__ import annotations

import os  # noqa: F401 - re-exported namespace
from dataclasses import dataclass, field  # noqa: F401 - re-exported namespace
from datetime import datetime, timedelta, timezone  # noqa: F401 - re-exported namespace
from typing import Any, Callable  # noqa: F401 - re-exported namespace

from src.automation import engine as engine_mod  # noqa: F401 - re-exported namespace
from src.automation import guards  # noqa: F401 - re-exported namespace
from src.automation import runtime_config as config_mod  # noqa: F401 - re-exported namespace
from src.automation import version as version_mod  # noqa: F401 - re-exported namespace
from src.automation.delivery import WorkflowTransport, fingerprint  # noqa: F401
from src.automation.host_transport import HostTransport  # noqa: F401 - re-exported namespace

# One responsibility per module; every name below is re-exported unchanged.
from src.automation.parts.scheduler.settings import (  # noqa: F401 - re-exported namespace
    ReportFn,
    TriggerInput,
    _SEEN,
    _SEEN_MAX,
    _already_ran,
    _default_report,
    _due_of,
    _mark_ran,
    _now,
    _seen_key,
    enabled,
    reset_seen,
)
from src.automation.parts.scheduler.runner import (  # noqa: F401 - re-exported namespace
    _report_run,
    _reported_send_status,
    handle,
)
from src.automation.parts.scheduler.triggers import (  # noqa: F401 - re-exported namespace
    agent_called,
    call_dropped,
    call_ended,
    request_event,
)
from src.automation.parts.scheduler.resume import (  # noqa: F401 - re-exported namespace
    _default_due_fetcher,
    _resume_question,
    resume_due,
)
from src.automation.parts.scheduler.optout import handle_inbound_stop  # noqa: F401
