"""Speech text normalization, currency-to-words and transcript cleanup.

Migrated from src/prompts.py in Task 2. Same behavior, new home.

Split layout (``src/prompts/parts/tts/``), loaded in this order by
``src/_source_parts.py``:

  numbers    number/price/magnitude → spoken words (Indonesian and English)
  time       clock, date and opening-hours → spoken Indonesian
  normalize  ``normalize_for_tts`` and the ``tts_markup_allowed`` switch
  pauses     ``insert_natural_pauses`` and its "important info" marker
  markup     ``sanitize_tts_markup`` and the sound-tag whitelist
  selftest   the module selftest run by ``python -m src.prompts.tts``

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.prompts.tts import ...``, ``dir()`` and the
``tts_markup_allowed`` monkeypatch seam keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/tts",
    ("numbers", "time", "normalize", "pauses", "markup", "selftest"),
)

del load_parts
