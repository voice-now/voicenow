"""Hasil dan kegagalan bertipe untuk Human Inbox (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class InboxStoreUnavailable(RuntimeError):
    """Supabase tidak terjangkau (atau tabel inbox belum dimigrasikan)."""


class InboxError(RuntimeError):
    """Permintaan inbox ditolak (validasi/otorisasi tenant)."""


@dataclass(frozen=True, slots=True)
class InboundRecord:
    """Hasil menyimpan satu pesan masuk (idempoten per ``event_id``)."""

    stored: bool
    duplicate: bool
    motif: str
    mode: str
    generation: int
    opted_out: bool

    def to_payload(self) -> dict[str, Any]:
        return {
            "stored": self.stored,
            "duplicate": self.duplicate,
            "reason": self.motif,
            "thread_mode": self.mode,
            "thread_generation": self.generation,
            "opted_out": self.opted_out,
        }
