"""Privacy v1.7 settings and the structured data-collection field."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final, Literal

from .validation import _require_text

# ---------------------------------------------------------------------------
# Privasi v1.7 — WAJIB pada setiap agent tenant (D-24)
# ---------------------------------------------------------------------------

PRIVACY_V17: Final = MappingProxyType(
    {
        "record_voice": False,
        # Probe 29 Nov 2026: API MENGABAIKAN delete_audio/delete_transcript_and_pii
        # selama retention_days masih -1 (retensi tak terbatas). retention_days=0
        # membuat kedua flag itu benar-benar berlaku (diverifikasi via GET agent).
        "retention_days": 0,
        "delete_audio": True,
        "delete_transcript_and_pii": True,
    }
)
"""Setelan privasi yang wajib dikirim pada setiap create/update agent tenant.

Voice Now tidak menyimpan audio atau transkrip percakapan; hanya metadata,
metering usage, tiket/booking, dan ``data_collection`` terstruktur.
"""


def privacy_v17() -> dict[str, Any]:
    """Salinan mutable setelan privasi v1.7 (payload HTTP ElevenLabs)."""
    return dict(PRIVACY_V17)


@dataclass(frozen=True, slots=True)
class AgentPrivacy:
    """Objek privasi agent; default aman dan tidak bisa diubah ke longgar."""

    record_voice: bool = False
    retention_days: int = 0
    delete_audio: bool = True
    delete_transcript_and_pii: bool = True

    def __post_init__(self) -> None:
        if self.record_voice or not self.delete_audio or not self.delete_transcript_and_pii:
            raise ValueError("privacy v1.7 D-24: record_voice=false and delete_*=true are required")
        if self.retention_days != 0:
            raise ValueError("privacy v1.7 D-24: retention_days must be 0")

    def to_payload(self) -> dict[str, Any]:
        return {
            "record_voice": self.record_voice,
            "retention_days": self.retention_days,
            "delete_audio": self.delete_audio,
            "delete_transcript_and_pii": self.delete_transcript_and_pii,
        }


# ---------------------------------------------------------------------------
# Data collection (Pro+ · Bisnis) — hasil terstruktur post-call
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DataCollectionField:
    """Satu field ``data_collection`` yang diekstrak ElevenLabs pasca-panggilan."""

    key: str
    type: Literal["string", "number", "boolean", "enum"] = "string"
    description: str = ""
    required: bool = False
    values: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_text(self.key, "Data field name", max_len=60)
        if self.type not in ("string", "number", "boolean", "enum"):
            raise ValueError("unknown data field kind")
        if len(self.description or "") > 200:
            raise ValueError("a data field description is limited to 200 characters")
        if len(self.values) > 20:
            raise ValueError("at most 20 data field options")
        for item in self.values:
            _require_text(item, "Data field options", max_len=80)

    def to_payload(self) -> dict[str, Any]:
        """Nilai ``platform_settings.data_collection[<key>]`` (``AnalysisProperty``).

        OpenAPI 29 Nov 2026: ``data_collection`` adalah objek berkunci ID field
        (bukan ``{"fields": [...]}``), dan tiap nilai hanya menerima
        ``type`` ∈ boolean/string/integer/number, ``description``, ``enum``.
        Tipe blueprint ``enum`` dikirim sebagai ``string`` + daftar ``enum``;
        ``key`` menjadi kunci objek sehingga tidak diulang di nilai, dan
        ``required`` tidak punya padanan di ``AnalysisProperty``.
        """
        field_type = "string" if self.type == "enum" else self.type
        row: dict[str, Any] = {
            "type": field_type,
            "description": self.description,
        }
        if self.values and field_type == "string":
            row["enum"] = list(self.values)
        return row

    def to_dict(self) -> dict[str, Any]:
        """Bentuk blueprint UI (``values`` + ``required`` selalu ada, §4.8)."""
        return {
            "key": self.key,
            "type": self.type,
            "description": self.description,
            "required": bool(self.required),
            "values": list(self.values),
        }
