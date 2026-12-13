"""Agent routes — request models for the draft/publish config endpoints.

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.routes.agent.shared import DEFAULT_AGENT_MODEL


# ---------- pydantic models (extra=forbid → field asing ditolak 422) ----------

class VoiceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    style: Literal["ramah", "profesional", "santai"] | None = None
    nuance: str | None = Field(default=None, max_length=120)
    provider: Literal["omni"] | None = None
    model: str | None = None
    voice_id: str | None = Field(default=None, max_length=120)

    @field_validator("model")
    @classmethod
    def elevenlabs_model(cls, value):
        # D-24: satu-satunya model voice adalah ElevenLabs ElevenAgents.
        if value is not None and value != DEFAULT_AGENT_MODEL:
            raise ValueError("model must be the ElevenLabs realtime model")
        return value

    @field_validator("voice_id")
    @classmethod
    def elevenlabs_voice(cls, value):
        # Voice id ElevenLabs bersifat opaque (dibuat di akun, bukan katalog lokal);
        # validasi ketat dilakukan saat provisioning memanggil API.
        if value is not None and not str(value).strip():
            raise ValueError("voice_id must not be blank")
        return value


class RulesCollect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: bool | None = None
    phone: bool | None = None
    pax: bool | None = None


class RulesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    collect: RulesCollect | None = None
    unsure: Literal["escalate", "reask"] | None = None
    human_request: Literal["transfer", "callback"] | None = None
    after_hours: Literal["answer_note", "info_only"] | None = None


class IntentsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    faq: bool | None = None
    reservation: bool | None = None
    escalation: bool | None = None


class WorkflowConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template: Literal["restoran", "villa", "klinik", "retail", "kustom"] | None = None
    auto_routing: bool | None = None
    intents: IntentsConfig | None = None
    timeout_seconds: int | None = Field(default=None, ge=3, le=30)
    fallback: Literal["offer_staff", "retry"] | None = None
    closing: str | None = Field(default=None, max_length=500)


class ExemplarsConfig(BaseModel):
    """KB-03: contoh gaya menjawab milik user — ikut draft→publish dan
    membawa re-render KB saat roll-out (render_knowledge_yaml kw exemplars).

    Min satu dari id/en berisi teks; kirim `null` (seluruh objek None) untuk
    menghapus dari draft. Shape divalidasi juga di render (sumber kebenaran
    kedua, karena agent_config bisa ditulis lewat jalur lain).
    """
    model_config = ConfigDict(extra="forbid")
    id: str | None = Field(default=None, max_length=8000)
    en: str | None = Field(default=None, max_length=8000)


class PatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    persona_id: str | None = Field(default=None, max_length=200)  # VP-06B: slug/uuid voice_personas; null/"" = clear
    language: Literal["id", "en", "auto"] | None = None  # bahasa default agen (menentukan greeting)
    # NFX-16: register sapaan — field terpisah (sinkron ADDRESS_REGISTERS).
    address_register: Literal["kak", "netral", "profesional", "bapak_ibu"] | None = None
    persona: str | None = Field(default=None, max_length=4000)
    greeting: str | None = Field(default=None, max_length=2000)
    voice: VoiceConfig | None = None
    rules: RulesConfig | None = None
    workflow: WorkflowConfigIn | None = None
    calendar: CalendarConfigIn | None = None  # B-02: kalender per-tenant (draft)
    exemplars: ExemplarsConfig | None = None  # KB-03: contoh gaya menjawab (draft)


class CalendarConfigIn(BaseModel):
    """B-02: kalender per-tenant — disimpan ke agent_config_draft.calendar.

    Kredensial OAuth tetap platform-level (GCAL_* env); yang per-tenant hanya
    calendar_id + tz_offset. enabled tanpa calendar_id → 422 di route.
    """
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    calendar_id: str | None = Field(default=None, min_length=3, max_length=200)
    tz_offset: str | None = Field(default=None, pattern=r"^[+-]\d{2}:\d{2}$")
