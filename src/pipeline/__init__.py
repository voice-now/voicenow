"""Pipeline giliran (turn) modular: teks/voice note → STT → LLM → TTS.

Modul ini hanya orkestrasi; adapter vendor tetap di :mod:`src.providers` dan
unduhan media masuk di :mod:`src.media`. Pemanggil (seam kanal/webhook) memakai
:func:`src.pipeline.turn.run_turn` tanpa mengimpor adapter konkret.
"""

from src.pipeline.turn import (
    DEFAULT_AUDIO_MIME,
    DEFAULT_SYSTEM_PROMPT,
    TurnResult,
    audio_media_of,
    run_turn,
)

__all__ = [
    "DEFAULT_AUDIO_MIME",
    "DEFAULT_SYSTEM_PROMPT",
    "TurnResult",
    "audio_media_of",
    "run_turn",
]
