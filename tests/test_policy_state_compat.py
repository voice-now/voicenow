"""Policy runtime state compatibility for v1.0.0/v1.0.1 files.

The consent removal dropped consent_version from the state body. Released
v1.0.x state files hashed a body that still included consent_version="c1.6";
effective_policy() validates that legacy format and rewrites the file once in
the current format instead of silently downgrading to candidate.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from src.policy_metadata import activate_policy_state, effective_policy

STAMP = "2026-11-01T00:00:00+00:00"
RECEIPT = "gate-receipt-1234"


def _hash(body: dict) -> str:
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _legacy_record(
    *,
    consent_version: str = "c1.6",
    effective_at: str = STAMP,
    approved_by: str = "owner",
    tamper: bool = False,
) -> dict:
    body = {
        "state_version": 1,
        "terms_version": "v1.9",
        "privacy_version": "v1.7",
        "consent_version": consent_version,
        "status": "active",
        "effective_at": effective_at,
        "approved_by": approved_by,
    }
    hash_body = dict(body)
    if tamper:
        hash_body["approved_by"] = "someone-else"
    return {
        **body,
        "gate_receipt_sha256": hashlib.sha256(RECEIPT.encode()).hexdigest(),
        "integrity_sha256": _hash(hash_body),
    }


def _write_state(tmp_path: Path, record: dict) -> Path:
    tmp_path.chmod(0o700)
    path = tmp_path / "policy_state.json"
    path.write_text(json.dumps(record, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    path.chmod(0o600)
    return path


def test_legacy_v1_state_is_accepted_migrated_and_rewritten(tmp_path: Path) -> None:
    legacy = _legacy_record()
    path = _write_state(tmp_path, legacy)
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)

    policy = effective_policy(state_file=str(path), now=now)
    assert policy == {
        "terms_version": "v1.9",
        "privacy_version": "v1.7",
        "status": "active",
        "effective_at": STAMP,
    }
    assert "consent_version" not in policy

    rewritten = json.loads(path.read_text(encoding="utf-8"))
    assert "consent_version" not in rewritten
    assert rewritten["approved_by"] == "owner"
    assert rewritten["gate_receipt_sha256"] == legacy["gate_receipt_sha256"]
    assert rewritten["integrity_sha256"] != legacy["integrity_sha256"]
    assert rewritten["integrity_sha256"] == _hash(
        {k: rewritten[k] for k in (
            "state_version", "terms_version", "privacy_version", "status",
            "effective_at", "approved_by",
        )}
    )
    assert path.stat().st_mode & 0o777 == 0o600

    # Later reads use the new format and are stable.
    before = path.read_bytes()
    assert effective_policy(state_file=str(path), now=now) == policy
    assert path.read_bytes() == before


def test_new_format_state_is_active_and_not_rewritten(tmp_path: Path) -> None:
    path = tmp_path / "policy_state.json"
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    written = activate_policy_state(
        confirmed=True,
        approved_by="owner",
        gate_receipt=RECEIPT,
        effective_at=STAMP,
        state_file=str(path),
        now=now,
    )
    assert written["status"] == "active"
    before = path.read_bytes()
    policy = effective_policy(state_file=str(path), now=now)
    assert policy == {
        "terms_version": "v1.9",
        "privacy_version": "v1.7",
        "status": "active",
        "effective_at": STAMP,
    }
    assert path.read_bytes() == before


def test_legacy_state_with_bad_integrity_is_rejected_without_rewrite(tmp_path: Path) -> None:
    legacy = _legacy_record(tamper=True)
    path = _write_state(tmp_path, legacy)
    before = path.read_bytes()
    policy = effective_policy(
        state_file=str(path), now=datetime(2026, 12, 1, tzinfo=timezone.utc)
    )
    assert policy == {
        "terms_version": "v1.9",
        "privacy_version": "v1.7",
        "status": "candidate",
        "effective_at": None,
    }
    assert path.read_bytes() == before


def test_unknown_legacy_consent_version_is_rejected(tmp_path: Path) -> None:
    legacy = _legacy_record(consent_version="c9.9")
    path = _write_state(tmp_path, legacy)
    before = path.read_bytes()
    policy = effective_policy(
        state_file=str(path), now=datetime(2026, 12, 1, tzinfo=timezone.utc)
    )
    assert policy["status"] == "candidate"
    assert path.read_bytes() == before


def test_future_legacy_state_stays_candidate_until_due_without_rewrite(tmp_path: Path) -> None:
    legacy = _legacy_record(effective_at="2027-01-01T00:00:00+00:00")
    path = _write_state(tmp_path, legacy)
    before = path.read_bytes()
    policy = effective_policy(
        state_file=str(path), now=datetime(2026, 12, 1, tzinfo=timezone.utc)
    )
    assert policy["status"] == "candidate"
    assert path.read_bytes() == before
    # Once due, the same legacy file validates and migrates to active.
    policy = effective_policy(
        state_file=str(path), now=datetime(2027, 1, 2, tzinfo=timezone.utc)
    )
    assert policy["status"] == "active"
    assert "consent_version" not in json.loads(path.read_text(encoding="utf-8"))
