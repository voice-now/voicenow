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

Split layout (``parts/engine``), imported in this order:

  settings   run depth, default ask timeout and the ask timeout policy
  models     Transport, DryRunTransport, Context, StepResult, RunResult, cursor
  core       AutomationEngine: one version, one event, step by step
  helpers    the interactive dry run

This module is a monkeypatch seam: callers and tests swap
``AutomationEngine``, ``Context``, ``dry_run`` and the step helpers on this
path. The parts are ordinary modules; this module imports them in order and
re-exports every name, so every call site, ``from ... import`` and ``dir()``
stay unchanged.
"""

from __future__ import annotations

from datetime import datetime, timedelta  # noqa: F401 - re-exported namespace
from typing import Any, Callable, Protocol  # noqa: F401 - re-exported namespace
from dataclasses import dataclass, field  # noqa: F401 - re-exported namespace

from src.automation import guards  # noqa: F401 - re-exported namespace
from src.automation.version import compare, fill, walk  # noqa: F401 - re-exported namespace

# One responsibility per module; every name below is re-exported unchanged.
from src.automation.parts.engine.settings import (  # noqa: F401 - re-exported namespace
    DEFAULT_ASK_TIMEOUT,
    MAX_RUN_DEPTH,
    _ask_timeout,
)
from src.automation.parts.engine.models import (  # noqa: F401 - re-exported namespace
    Context,
    DryRunTransport,
    RunResult,
    StepResult,
    Transport,
    _continuation,
)
from src.automation.parts.engine.core import AutomationEngine  # noqa: F401
from src.automation.parts.engine.helpers import _, dry_run  # noqa: F401

__all__ = [
    "AutomationEngine", "Context", "DryRunTransport", "MAX_RUN_DEPTH",
    "RunResult", "StepResult", "Transport", "dry_run", "walk",
]
