"""Media reference carried by normalized inbound channel events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

@dataclass(frozen=True, slots=True)
class MediaRef:
    """Referensi media tanpa mengunduh isinya (privacy-first)."""

    kind: Literal["image", "audio", "video", "document", "sticker", "unknown"] = "unknown"
    mime_type: str | None = None
    provider_id: str | None = None
    caption: str | None = None
