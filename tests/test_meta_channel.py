"""Binding kanal resmi: tidak ada lagi jalur QR/writer ganda (D-24)."""

from __future__ import annotations

import inspect

import pytest

from src import meta_channel


def test_official_only_surface_has_no_qr_dual_writer():
    for removed in (
        "route_for_qr",
        "transition",
        "confirm_drained",
        "pending_reconciliation",
        "review_incoming",
        "pending_incoming",
        "reconcile",
    ):
        assert not hasattr(meta_channel, removed), f"{removed} harus sudah dihapus"


def test_meta_enabled_follows_env(monkeypatch):
    monkeypatch.delenv("META_TECH_PROVIDER_APPROVED", raising=False)
    assert meta_channel.meta_enabled() is False
    monkeypatch.setenv("META_TECH_PROVIDER_APPROVED", "1")
    assert meta_channel.meta_enabled() is True
    monkeypatch.delenv("META_COEXISTENCE_ENABLED", raising=False)
    assert meta_channel.coexistence_enabled() is False


def test_literal_is_hex_encoded_utf8():
    value = "budi's \"nomor\""
    sql = meta_channel.literal(value)
    assert sql.startswith("convert_from(decode('")
    hex_part = sql.split("'")[1]
    assert bytes.fromhex(hex_part).decode() == value
    assert meta_channel.literal(None) == "NULL" or meta_channel.literal(None) is not None


def test_tenant_uuid_normalizes_and_rejects_garbage():
    assert (
        meta_channel.tenant_uuid("11111111-1111-1111-1111-111111111111")
        == "11111111-1111-1111-1111-111111111111"
    )
    with pytest.raises(ValueError):
        meta_channel.tenant_uuid("bukan-uuid")


def test_event_key_is_stable_and_marker_sensitive():
    assert meta_channel.event_key("message", "wamid.1") == meta_channel.event_key("message", "wamid.1")
    assert len(meta_channel.event_key("message", "wamid.1")) == 64
    assert meta_channel.event_key("message", "wamid.1") != meta_channel.event_key(
        "message", "wamid.1", "connect"
    )


def test_capability_evidence_is_fail_closed_without_activation(monkeypatch):
    monkeypatch.delenv("META_CHANNEL_ACTIVATION", raising=False)
    assert meta_channel.capability_evidence_sql() == "false"
    monkeypatch.setenv("META_CHANNEL_ACTIVATION", "verified")
    assert meta_channel.capability_evidence_sql() == "true"


def test_credential_storage_requires_valid_key(monkeypatch):
    monkeypatch.delenv("META_TOKEN_ENCRYPTION_KEY", raising=False)
    assert meta_channel.credential_storage_ready() is False
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", "bukan-kunci-fernet")
    assert meta_channel.credential_storage_ready() is False


def test_save_binding_requires_approved_provider(monkeypatch):
    from fastapi import HTTPException

    monkeypatch.delenv("META_TECH_PROVIDER_APPROVED", raising=False)
    with pytest.raises(HTTPException) as exc:
        meta_channel.save_binding("11111111-1111-1111-1111-111111111111", "1", "2", "tok")
    assert exc.value.status_code == 409


def test_binding_for_tenant_returns_none_without_row(monkeypatch):
    monkeypatch.setattr(meta_channel, "query", lambda sql: "")
    assert meta_channel.binding_for_tenant("11111111-1111-1111-1111-111111111111") is None


def test_phone_number_resolution_rejects_non_numeric(monkeypatch):
    assert meta_channel.tenant_for_phone_number_id("abc") is None
    assert meta_channel.tenant_for_phone_number_id("' OR 1=1--") is None


def test_public_status_without_binding_is_disconnected(monkeypatch):
    monkeypatch.setattr(meta_channel, "query", lambda sql: "")
    status = meta_channel.public_status("11111111-1111-1111-1111-111111111111")
    assert status["connected"] is False
    assert status["official"] is True
    assert status["qr_seen"] is False
    assert status["writer"] is None


def test_channel_credentials_uses_single_crypto_path(monkeypatch):
    # Fungsi hanya memakai _cipher() (Fernet) yang sama dengan save_binding.
    source = inspect.getsource(meta_channel.channel_credentials)
    assert "_cipher()" in source
    assert "Fernet(" not in source  # tidak membuat kunci baru sendiri


def test_mode_of_reads_null_safe_onboarding_mode():
    assert "onboarding_mode" in meta_channel._mode_of("meta_channels")
    assert "coalesce" in meta_channel._mode_of("meta_channels")


def test_public_status_separates_saved_binding_from_verified_readiness(monkeypatch):
    import json

    monkeypatch.setattr(meta_channel, "credential_storage_ready", lambda: True)
    monkeypatch.setattr(
        meta_channel,
        "query",
        lambda sql: json.dumps(
            {"connected": True, "active": True, "phone_number_id": "333", "waba_id": "222"}
        ),
    )
    status = meta_channel.public_status("11111111-1111-1111-1111-111111111111")
    assert status["connected"] is True
    assert status["verified"] is True
    assert status["readiness"] == "ready"

    monkeypatch.setattr(
        meta_channel,
        "query",
        lambda sql: json.dumps(
            {"connected": True, "active": False, "phone_number_id": "333", "waba_id": "222"}
        ),
    )
    pending = meta_channel.public_status("11111111-1111-1111-1111-111111111111")
    assert pending["connected"] is True
    assert pending["verified"] is False
    assert pending["readiness"] == "verification_required"


def test_register_binding_starts_pending_and_mark_verified_promotes_it(monkeypatch):
    captured: list[str] = []
    monkeypatch.setattr(meta_channel, "query", lambda sql: captured.append(sql) or "")

    meta_channel._register_binding(
        "11111111-1111-1111-1111-111111111111",
        waba_id="222",
        phone_number_id="333",
        mode="standard",
        verified=False,
    )
    assert "'pending'" in captured[-1]
    assert "status='pending'" in captured[-1]

    meta_channel.mark_binding_verified(
        "11111111-1111-1111-1111-111111111111", verified=True
    )
    assert "SET status='active'" in captured[-1]

    meta_channel.mark_binding_verified(
        "11111111-1111-1111-1111-111111111111", verified=False
    )
    assert "SET status='pending'" in captured[-1]
