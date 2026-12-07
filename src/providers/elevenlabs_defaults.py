"""Default vendor yang dipisahkan dari ``src/contracts/d24.py`` (Task 0.2.6).

Ini satu-satunya modul di ``src/providers`` yang boleh memuat konstanta
ElevenLabs/model vendor. Modul kontrak netral (``base``, ``llm``, ``stt``,
``tts``, ``realtime``, ``openai_compat``, ``stub``, ``registry``) tidak boleh
mengimpornya. ``src/contracts/d24.py`` tetap me-re-export nama-nama ini agar
test dan pemanggil staging nol regresi.
"""

from __future__ import annotations

from typing import Final

ELEVENLABS_REALTIME_MODEL: Final = "eleven_realtime_v1_mini"
"""Model realtime ElevenAgents untuk semua agent tenant (D-24)."""

ELEVENLABS_TTS_MODEL: Final = "eleven_v4_turbo"
"""Model TTS ElevenLabs untuk agent tenant (probe 27-28 Nov 2026)."""

LLM_MODEL_FAST: Final = "qwen36-35b-a3b"
"""Preset LLM "Hemat" untuk agent tenant (D-24)."""

LLM_MODEL_DEEP_DEFAULT: Final = "gemini-3-flash-preview"
"""Model "Penalaran Mendalam" aman-margin (GET /v1/convai/llm/list, 29 Nov 2026)."""

LLM_DEEP_CANDIDATES: Final = (
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gpt-5.1",
    "gemini-3-pro-preview",
)
"""Kandidat model deep yang masih diterima compiler/provisioning."""

DEFAULT_DEMO_VOICE_ID: Final = "21m00Tcm4TlvDq8ikWAM"
"""TODO(verify): voice kurasi default untuk demo/dry-run (Rachel, publik ElevenLabs)."""

__all__ = [
    "DEFAULT_DEMO_VOICE_ID",
    "ELEVENLABS_REALTIME_MODEL",
    "ELEVENLABS_TTS_MODEL",
    "LLM_DEEP_CANDIDATES",
    "LLM_MODEL_DEEP_DEFAULT",
    "LLM_MODEL_FAST",
]
