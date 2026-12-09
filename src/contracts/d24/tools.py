"""Managed action catalogue and the per-action configuration shape."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Literal, Mapping

from .validation import _mapping_row, _reject_unknown

ManagedToolKind = Literal["handoff", "note", "booking", "notify", "webhook"]
"""Aksi terkelola yang boleh dipilih pemilik bisnis (bukan tool bebas)."""

MANAGED_TOOL_KINDS: Final = ("handoff", "note", "booking", "notify", "webhook")
"""Urutan katalog aksi; dipakai validasi langkah ``type="tool"`` dan aksi tenant."""


@dataclass(frozen=True, slots=True)
class ManagedToolConfig:
    kind: str
    enabled: bool = True
    label: str = ""
    webhook_url: str = ""
    webhook_name: str = ""
    notify_channel: str = "whatsapp"
    notify_target: str = ""
    secret_ref: str = ""

    def __post_init__(self) -> None:
        if self.kind not in MANAGED_TOOL_KINDS:
            raise ValueError("unknown action kind")
        if len(self.label or "") > 80:
            raise ValueError("action names are limited to 80 characters")
        if self.notify_channel not in ("whatsapp", "email"):
            raise ValueError("unknown notification channel")
        if len(self.webhook_url or "") > 2048:
            raise ValueError("the destination address is too long")
        if self.webhook_url and not self.webhook_url.strip().startswith("https://"):
            raise ValueError("the destination address must use HTTPS")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "enabled": bool(self.enabled),
            "label": self.label,
            "webhook_url": self.webhook_url,
            "webhook_name": self.webhook_name,
            "notify_channel": self.notify_channel,
            "notify_target": self.notify_target,
            "secret_ref": self.secret_ref,
        }

    def to_ui_dict(self) -> dict[str, Any]:
        row = self.to_dict()
        row.pop("secret_ref", None)
        return row

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ManagedToolConfig":
        row = _mapping_row(data, "Action")
        allowed = {
            "kind",
            "enabled",
            "label",
            "webhook_url",
            "webhook_name",
            "notify_channel",
            "notify_target",
        }
        _reject_unknown(row, allowed, prefix="Action")
        return cls(
            kind=str(row.get("kind") or ""),
            enabled=bool(row.get("enabled", True)),
            label=str(row.get("label") or ""),
            webhook_url=str(row.get("webhook_url") or ""),
            webhook_name=str(row.get("webhook_name") or ""),
            notify_channel=str(row.get("notify_channel") or "whatsapp"),
            notify_target=str(row.get("notify_target") or ""),
        )
