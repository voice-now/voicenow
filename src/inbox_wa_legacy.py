"""Legacy fail-closed compatibility surface (dulu di :mod:`src.inbox_wa`)."""

from __future__ import annotations

import os
from typing import Any

from src.inbox_text import norm_text, number_digits


# ---------------------------------------------------------------------------
# Kompatibilitas legacy (fail-closed) — lihat docstring modul
# ---------------------------------------------------------------------------


def mode() -> str | None:
    """Legacy compat: kanal resmi aktif → ``'official'``, selain itu ``None``.

    Jalur QR/WhatsApp Web sudah dihapus; modul lama yang memakai nilai ini akan
    berhenti lebih awal (fail-closed) alih-alih mencoba DOM/Playwright.
    """
    return "official" if os.environ.get("META_TECH_PROVIDER_APPROVED") == "1" else None


def sends_enabled() -> bool:
    """Legacy compat: pengirim lama (container/QR) sudah pensiun → selalu False."""
    return False


def conversation_key(title: Any) -> tuple[str, str] | None:
    """Kunci percakapan dari judul chat: nomor resmi atau nama tampilan."""
    digits = number_digits(title)
    if digits:
        return digits, "number"
    name = norm_text(title).strip()
    if not name or len(name) > 120:
        return None
    return "name:" + name, "name"


def admitted(title: Any, activation: dict | None) -> bool:
    """Legacy compat: kanal resmi tidak memakai allowlist judul lagi."""
    return conversation_key(title) is not None


def activation(tenant_id: str, *, max_age: float = 45.0, wait: bool = False) -> dict | None:
    """Legacy compat: aktivasi sekarang diputuskan usage gate, bukan adapter DOM."""
    return None


def _fetch_activation(tenant_id: str) -> dict | None:  # noqa: N802 — nama legacy
    return activation(tenant_id)


def reset_activation() -> None:
    return None


def _vertical() -> str:
    return os.environ.get("TENANT_VERTICAL", "").strip() or "default"


def _notice() -> str | None:
    return None


def staff_verified_conversation(c: Any, tenant: str, conversation: str) -> None:
    """Legacy compat (deprecated): identitas staf kini dari thread Supabase.

    Modul tiket/promise masih memanggil fungsi ini dengan kursor SQLite. Jalur itu
    sudah tidak punya bukti identitas sah, jadi fungsi ini **selalu** ``None``
    (fail-closed) sampai pemanggilnya pindah ke :func:`send_staff_reply`.
    """
    return None


def queue_staff_reply(
    tenant: str, conversation: str, text: str, actor: str, *, idempotency_key: str | None = None
) -> dict:
    """Legacy compat (deprecated): antrean SQLite container sudah tidak ada."""
    return {"status": "skipped", "reason": "legacy_sender_retired"}


def queue_workflow_reply(
    tenant: str, recipient: str, text: str, key: str, *, question: dict | None = None
) -> dict:
    """Legacy compat (deprecated): balasan otomasi lewat adapter resmi, bukan antrean."""
    return {"status": "skipped", "reason": "legacy_sender_retired"}


def send_followup(client: Any, recipient: str, text: str, dispatch_guard: Any = None) -> dict:
    """Legacy compat (deprecated): follow-up tiket harus memakai ``send_staff_reply``."""
    return {"status": "skipped", "reason": "legacy_sender_retired"}


def tick(client: Any, events: list) -> None:
    """Legacy compat (deprecated): listener DOM WhatsApp Web sudah dihapus."""
    return None
