"""Policy metadata — versions, retention constants and metadata validation.

Part of ``src/policy_metadata``; see ``src/policy_metadata/__init__.py``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

TERMS_VERSION = "v1.9"
PRIVACY_VERSION = "v1.7"
# c1.6 (AIH-LAUNCH-20261107): sections 2-3 distinguish incoming chat replies
# from reviewed ticket follow-ups; a customer need not have made a voice call.
CONSENT_VERSION = "c1.6"
STATUS_CANDIDATE = "candidate"
STATUS_ACTIVE = "active"


def demo_text_candidate() -> dict[str, Any]:
    """Keep the separately versioned internal demo candidate pinned.

    These hashes bind the exact candidate documents, not their effective date.
    The candidate is opt-in for attended internal evaluation only.
    """
    return {
        "terms_version": "v1.8",
        "privacy_version": "v1.4",
        "consent_version": "demo-text-20261022-v2",
        "status": STATUS_CANDIDATE,
        "effective_at": None,
        "privacy_sha256": "30ca4526d3a47348c5c771746b69e6763cbc3d397c94e87ee739811e827bf29e",
        "terms_sha256": "4b834c18c2e58b752555bf37f2767f40413888d7cd2772f9b99a51c493dff559",
    }


# Jam retensi aktual yang disetujui (hari). full_audio_transcript tidak
# disimpan sama sekali (DP-1/DP-2: src/metrics.py, src/pipeline/core.py).
FULL_AUDIO_TRANSCRIPT_RETAINED = False
TICKETS_POST_VERIFIED_DELETE_DAYS = 30
SNAPSHOT_RETENTION_DAYS = 30
DELETION_LEDGER_MIN_DAYS = 37
TECHNICAL_LOG_RETENTION_DAYS = 14
# Kategori yang tidak pernah disentuh tool purge (src/retention/ hanya
# menyentuh TENANT_TABLES; tidak ada tabel billing/consent di SQLite lokal).
PURGE_EXCLUSIONS = ("billing", "consent")


class PolicyError(Exception):
    """Aktivasi/metadata kebijakan ditolak."""


def current_policy() -> dict[str, Any]:
    """Default kandidat apa adanya — UI melabeli candidate secara eksplisit."""
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": STATUS_CANDIDATE,
        "effective_at": None,
    }


def _parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def validate_policy(payload: object) -> dict[str, Any]:
    """Sanitasi metadata; yang hilang/rusak = default candidate.

    Tidak pernah diam-diam mengklaim active atau versi yang lebih baru:
    versi harus sama dengan konstanta modul, active wajib membawa
    effective_at ISO yang valid. Kunci asing dibuang.
    """
    default = current_policy()
    if not isinstance(payload, dict):
        return default
    raw: dict[Any, Any] = payload  # type: ignore[assignment]
    pairs: list[tuple[Any, Any]] = list(raw.items())
    data: dict[str, Any] = {k: v for k, v in pairs if isinstance(k, str)}
    if (
        data.get("terms_version") != TERMS_VERSION
        or data.get("privacy_version") != PRIVACY_VERSION
        or data.get("consent_version") != CONSENT_VERSION
    ):
        return default
    status = data.get("status")
    if status not in (STATUS_CANDIDATE, STATUS_ACTIVE):
        return default
    effective = data.get("effective_at")
    if effective is None:
        return default if status == STATUS_ACTIVE else dict(default)
    if _parse_ts(effective) is None:
        return default
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "consent_version": CONSENT_VERSION,
        "status": status,
        "effective_at": effective,
    }
