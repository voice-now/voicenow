"""Mesin otomasi (D-19, D-C). Satu eksekutor untuk uji (dry-run) dan jalan nyata.

Pemisahan yang disengaja:

- **Uji (dry-run)** tidak pernah memanggil `transport`. Semua langkah dicatat
  sebagai "akan berjalan" beserta teks yang sudah diisi variabel contoh. Diuji
  dari log pengirim, bukan dari janji di UI (acceptance F5).
- **Jalan nyata** memanggil `transport` yang disediakan pemanggil (container
  tenant). Semua keputusan kirim ke pelanggan lewat `src.automation.guards`.

Langkah `wait` tidak diblokir di mesin: hasil `waiting` membawa titik lanjut
(`resume`) yang disimpan pemanggil ke `automation_runs`, sehingga restart
melanjutkan alih-alih mengulang. Kedalaman `run` dibatasi 3 untuk mencegah
lingkaran.

Split layout (``parts/engine``), loaded in this order by
``src/_source_parts.py``:

  settings   run depth, default ask timeout and the ask timeout policy
  models     Transport, DryRunTransport, Context, StepResult, RunResult, cursor
  core       AutomationEngine: one version, one event, step by step
  helpers    the interactive dry run and ``__all__``

This module is a monkeypatch seam: callers and tests swap
``AutomationEngine``, ``Context``, ``dry_run`` and the step helpers on this
path. The parts are executed into this module's namespace, not imported as
submodules, so every call site, ``from ... import`` and ``dir()`` stay
unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/engine",
    (
        "settings",
        "models",
        "core",
        "helpers",
    ),
)

del load_parts
