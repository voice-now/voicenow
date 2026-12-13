"""Speech text normalization, currency-to-words and transcript cleanup.

Migrated from src/prompts.py in Task 2. Same behavior, new home.

Split layout (``src/prompts/parts/tts/``), imported in this order:

  numbers    number/price/magnitude → spoken words (Indonesian and English)
  time       clock, date and opening-hours → spoken Indonesian
  normalize  ``normalize_for_tts`` and the ``tts_markup_allowed`` switch
  pauses     ``insert_natural_pauses`` and its "important info" marker
  markup     ``sanitize_tts_markup`` and the sound-tag whitelist
  selftest   the module selftest run by ``python -m src.prompts.tts``

Every name the parts define is re-exported here unchanged, so
``from src.prompts.tts import ...`` and ``dir()`` keep working. This module is
also a monkeypatch seam (``tests/prompt_golden_cases.py`` swaps
``tts_markup_allowed`` on this path), so the parts resolve that name through
this module at call time instead of binding it at import time.
"""

from __future__ import annotations

# numbers
from src.prompts.parts.tts.numbers import (
    _EN_MAG,
    _EN_TEENS,
    _EN_TENS,
    _EN_UNITS,
    _MAGNITUDE,
    _RP_RE,
    _SPACE_TH_RP_RE,
    _SPACE_TH_UNIT_RE,
    _TEENS,
    _TENS,
    _TH_RUPIAH_RE,
    _UNITS,
    _en_int_to_words,
    _en_rupiah_to_words,
    _en_three_digits,
    _en_two_digits,
    _int_to_words,
    _rupiah_with_magnitude,
    _rupiah_with_magnitude_en,
    _three_digits_to_words,
    rupiah_to_words,
    spell_rupiah,
)

# time
from src.prompts.parts.tts.time import (
    _BULAN_ID,
    _HOURS24_RE,
    _HOURS_RANGE_RE,
    _PERIODE_DINI,
    _TANGGAL_SLASH_RE,
    _TIME_RE,
    _periode,
    _time_to_words,
    hours_to_speech,
    time_words_id,
)

# normalize
from src.prompts.parts.tts.normalize import normalize_for_tts, tts_markup_allowed

# pauses
from src.prompts.parts.tts.pauses import _PAUSE_INFO_RE, insert_natural_pauses

# markup
from src.prompts.parts.tts.markup import SOUND_TAGS, sanitize_tts_markup

__all__ = [
    "SOUND_TAGS",
    "_BULAN_ID",
    "_EN_MAG",
    "_EN_TEENS",
    "_EN_TENS",
    "_EN_UNITS",
    "_HOURS24_RE",
    "_HOURS_RANGE_RE",
    "_MAGNITUDE",
    "_PAUSE_INFO_RE",
    "_PERIODE_DINI",
    "_RP_RE",
    "_SPACE_TH_RP_RE",
    "_SPACE_TH_UNIT_RE",
    "_TANGGAL_SLASH_RE",
    "_TEENS",
    "_TENS",
    "_TH_RUPIAH_RE",
    "_TIME_RE",
    "_UNITS",
    "_en_int_to_words",
    "_en_rupiah_to_words",
    "_en_three_digits",
    "_en_two_digits",
    "_int_to_words",
    "_periode",
    "_rupiah_with_magnitude",
    "_rupiah_with_magnitude_en",
    "_three_digits_to_words",
    "_time_to_words",
    "hours_to_speech",
    "insert_natural_pauses",
    "normalize_for_tts",
    "rupiah_to_words",
    "sanitize_tts_markup",
    "spell_rupiah",
    "time_words_id",
    "tts_markup_allowed",
]

if __name__ == "__main__":  # python -m src.prompts.tts
    from src.prompts.parts.tts.selftest import _selftest

    _selftest()
