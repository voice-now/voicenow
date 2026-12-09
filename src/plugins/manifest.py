"""Kontrak manifest plugin (Pydantic v2) — §2.8 spesifikasi ekstraksi core.

Manifest hanya memuat **nama** env rahasia (``secret_env``), tidak pernah nilai.
Nilai disuntikkan registry dari environment saat memanggil plugin.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from src.contracts.d24 import TOOL_WEBHOOK_TIMEOUT_S


class PluginToolSpec(BaseModel):
    """Satu tool yang diekspos plugin lewat HTTP."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    description: str = Field(max_length=500)
    parameters: dict[str, Any] = Field(default_factory=dict)  # JSON Schema
    side_effect: Literal["read", "write", "external"] = "read"
    idempotent: bool = False
    timeout_s: float = float(TOOL_WEBHOOK_TIMEOUT_S)  # 15 dtk, dari src/contracts/d24/constants.py


class PluginAuthSpec(BaseModel):
    """``hmac`` = X-VoiceNow-Signature atas body mentah (pola automation/webhook.py)."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["hmac", "bearer", "none"] = "hmac"
    secret_env: str = ""  # nama env di sisi core, bukan nilainya
    header: str = "X-VoiceNow-Signature"


class PluginManifest(BaseModel):
    """Manifest plugin pihak ketiga; sumber schema tool yang boleh dipanggil agen."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1"] = "1"
    name: str = Field(pattern=r"^[a-z][a-z0-9-]{2,63}$")  # "booking", "sales"
    display_name: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = ""
    vendor: str = ""
    homepage: HttpUrl | None = None
    tools: list[PluginToolSpec] = Field(min_length=1, max_length=50)
    auth: PluginAuthSpec = Field(default_factory=PluginAuthSpec)
    events: list[Literal["ticket.created", "ticket.updated", "conversation.ended"]] = Field(
        default_factory=list
    )
    health_path: str = "/healthz"
    min_core_version: str = "1.0.0"

    @field_validator("tools")
    @classmethod
    def _unique_tool_names(cls, tools: list[PluginToolSpec]) -> list[PluginToolSpec]:
        names = [tool.name for tool in tools]
        if len(names) != len(set(names)):
            raise ValueError("nama tool duplikat dalam manifest")
        return tools

    def tool(self, name: str) -> PluginToolSpec | None:
        """Cari spec tool berdasarkan nama (None bila tidak ada)."""
        for tool in self.tools:
            if tool.name == name:
                return tool
        return None


__all__ = [
    "PluginAuthSpec",
    "PluginManifest",
    "PluginToolSpec",
]
