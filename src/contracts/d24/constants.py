"""Neutral model defaults and numeric limits shared by the D-24 contracts."""

from __future__ import annotations

from typing import Final

# Neutral agent defaults live here so the shared contract has no vendor import.
# Concrete adapters (providers/*) may override them per deployment; the values
# below are opaque placeholders, not credentials or account identifiers.
DEFAULT_REALTIME_MODEL: Final = "realtime-v1"
DEFAULT_TTS_MODEL: Final = "tts-v1"
DEFAULT_DEMO_VOICE_ID: Final = "demo-voice"
LLM_MODEL_FAST: Final = "qwen36-35b-a3b"
LLM_MODEL_DEEP_DEFAULT: Final = "gemini-3-flash-preview"
LLM_DEEP_CANDIDATES: Final = (
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
    "gpt-5.1",
    "gemini-3-pro-preview",
)


# ===========================================================================
# Adopsi 13 fitur ElevenAgents (ELEVENAGENTS-13-ADOPTION — 29 November 2026)
#
# Kontrak "Full Guided": pemilik bisnis mengisi form/kartu bahasa Indonesia,
# backend mengompilasi ke payload resmi ElevenLabs. Semua tipe di bawah murni
# (tanpa I/O) dan tidak pernah memuat nilai secret.
#
# Sumber kebenaran perilaku: runs/ELEVENAGENTS-13-ADOPTION/CONTRACTS.md.
# ===========================================================================

WORKFLOW_NODE_TYPES: Final = ("converse", "tool", "transfer", "end")
WORKFLOW_MAX_NODES: Final = 20
WORKFLOW_MAX_EDGES: Final = 30
PROCEDURE_MAX_STEPS: Final = 8
EVALUATION_MAX_CRITERIA: Final = 8
GUARDRAIL_CUSTOM_MAX: Final = 5
GUARDRAIL_CUSTOM_MAX_CHARS: Final = 200
TOOL_WEBHOOK_TIMEOUT_S: Final = 15
# LLM_MODEL_FAST / LLM_MODEL_DEEP_DEFAULT / LLM_DEEP_CANDIDATES didefinisikan
# di bagian atas modul ini (kontrak netral, tanpa impor vendor).
# DEFAULT_DEMO_VOICE_ID juga didefinisikan di atas (placeholder netral).
KB_CRAWL_MAX_PAGES: Final = 10
