"""Provenance prompt aman-privasi (B3 VOICE-REFACTOR-20261107).

Metadata diagnosis pada seam yang sudah ada (builder prompt + telemetri
giliran): revisi kebijakan, mode/composer, dan keputusan per section. Nilai
yang direkam HANYA kode/enum pendek — tanpa isi prompt, teks penelepon,
payload tool, atau nomor; penyaring akhir tetap allowlist `turn_metrics_only`
(DATA-PRIV). Kegagalan pencatatan tidak mengganggu render (best-effort).
"""

from __future__ import annotations

from contextvars import ContextVar

_CURRENT: ContextVar[dict | None] = ContextVar("prompt_provenance", default=None)

_ALLOWED_SOURCES = {"kb", "demo", "profil", "global", "error", "fallback"}


def start(mode: str, composer: str) -> None:
    """Mulai sesi provenance untuk satu render prompt (dipanggil builder)."""
    from src.speech_policy import REVISION

    _CURRENT.set({
        "policy_revision": REVISION,
        "mode": str(mode or "")[:8],
        "composer": str(composer or "")[:16],
        "sections": [],
    })


def record(name: object, source: str, reason: str = "") -> None:
    """Catat keputusan satu section (best-effort; tanpa konten)."""
    cur = _CURRENT.get()
    if cur is None:
        return
    try:
        cur["sections"].append({
            "name": str(name or "")[:32],
            "source": source if source in _ALLOWED_SOURCES else "lain",
            "reason": str(reason or "")[:80],
        })
    except Exception:
        pass  # diagnosis tidak boleh mengganggu render


def current() -> dict | None:
    """Snapshot provenance render terakhir (None bila belum ada).

    Salinan mendalam: snapshot yang dibawa thread lain TIDAK boleh berubah
    diam-diam saat render berikutnya menambah section (list/dict bersama)."""
    cur = _CURRENT.get()
    if not cur:
        return None
    snap = dict(cur)
    snap["sections"] = [dict(s) for s in cur.get("sections") or []]
    return snap


def reset() -> None:
    """Kosongkan provenance (test isolation / pergantian konteks)."""
    _CURRENT.set(None)
