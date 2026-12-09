"""PR-1: Generic ticket engine. Schema driven by profile (vertical).

Split layout (``src/parts/ticket/``), loaded in this order by
``src/_source_parts.py``:

  common    honorific name guard, tenant/call scope, unsaved result, relay
  slots     availability, search, create and update of typed tickets
  capture   NR-16 "record as-is": merge, length gate, business-hours gate
  escalate  NR-04 ask-for-staff and the per-call duplicate guard
  intent    HUM-03 deterministic caller-intent keyword detector

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.ticket import ...``, ``dir()`` and every
monkeypatched name on this path keep working unchanged.
"""
from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/ticket",
    ("common", "slots", "capture", "escalate", "intent"),
)

del load_parts
