"""One-time WhatsApp access-token links: single use, short expiry, encrypted."""

from __future__ import annotations

import json
import os

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from src import meta_channel, whatsapp_token_links

TENANT = "11111111-1111-1111-1111-111111111111"
LINK_ID = "33333333-3333-3333-3333-333333333333"
ACCESS_TOKEN = "EAAG-one-time-link-secret"


@pytest.fixture(autouse=True)
def _encryption_key(monkeypatch):
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("MCP_TOKEN_LINK_TTL_MINUTES", raising=False)


def test_link_url_puts_the_secret_in_the_fragment():
    secret = whatsapp_token_links.link_secret()
    url = whatsapp_token_links.link_url("https://voice.example", secret)
    assert url == f"https://voice.example/connect/whatsapp-token#{secret}"
    # A fragment never reaches a server log or a Referer header.
    assert "?" not in url
    assert whatsapp_token_links.valid_link_shape(secret)


def test_ttl_defaults_and_clamps(monkeypatch):
    assert whatsapp_token_links.ttl_minutes() == 15
    monkeypatch.setenv("MCP_TOKEN_LINK_TTL_MINUTES", "999")
    assert whatsapp_token_links.ttl_minutes() == whatsapp_token_links.MAX_TTL_MINUTES
    monkeypatch.setenv("MCP_TOKEN_LINK_TTL_MINUTES", "nope")
    assert whatsapp_token_links.ttl_minutes() == whatsapp_token_links.DEFAULT_TTL_MINUTES


def test_create_requires_ids_together():
    with pytest.raises(HTTPException) as exc:
        whatsapp_token_links.create(TENANT, app_id="1")
    assert exc.value.status_code == 422


def test_create_stores_hash_and_public_ids_only(monkeypatch):
    seen: list[str] = []

    def fake_query(sql: str) -> str:
        seen.append(sql)
        return json.dumps(
            {
                "id": LINK_ID,
                "app_id": "111",
                "waba_id": "222",
                "phone_number_id": "333",
                "expires_at": "2026-12-09T10:15:00+00:00",
                "used_at": None,
            }
        )

    monkeypatch.setattr(meta_channel, "query", fake_query)
    secret, row = whatsapp_token_links.create(
        TENANT, app_id="111", waba_id="222", phone_number_id="333"
    )
    sql = "\n".join(seen)
    assert secret not in sql
    assert secret.encode().hex() not in sql
    assert whatsapp_token_links.link_hash(secret).encode().hex() in sql
    # Older unused links expire in the same statement.
    assert "used_at IS NULL AND expires_at > now()" in sql
    assert row["phone_number_id"] == "333"


def test_claim_is_none_for_unknown_or_garbage_secret(monkeypatch):
    monkeypatch.setattr(meta_channel, "query", lambda sql: "null")
    assert whatsapp_token_links.claim(TENANT, "not-a-link") is None
    assert whatsapp_token_links.claim(TENANT, "") is None


def test_claim_sql_is_the_single_use_gate(monkeypatch):
    seen: list[str] = []

    def fake_query(sql: str) -> str:
        seen.append(sql)
        return json.dumps(
            {
                "id": LINK_ID,
                "app_id": None,
                "waba_id": None,
                "phone_number_id": None,
                "expires_at": "2026-12-09T10:15:00+00:00",
                "used_at": "2026-12-09T10:01:00+00:00",
            }
        )

    monkeypatch.setattr(meta_channel, "query", fake_query)
    secret = whatsapp_token_links.link_secret()
    row = whatsapp_token_links.claim(TENANT, secret)
    assert row is not None
    sql = seen[0]
    assert "used_at IS NULL" in sql and "expires_at > now()" in sql
    assert whatsapp_token_links.link_hash(secret).encode().hex() in sql


def test_pending_token_round_trips_through_fernet(monkeypatch):
    encrypted = meta_channel.encrypt_secret(ACCESS_TOKEN)
    monkeypatch.setattr(
        meta_channel,
        "query",
        lambda sql: json.dumps({"id": LINK_ID, "encrypted_token": encrypted}),
    )
    assert whatsapp_token_links.pending_token(TENANT) == ACCESS_TOKEN


def test_pending_token_is_none_without_a_submitted_link(monkeypatch):
    monkeypatch.setattr(meta_channel, "query", lambda sql: "null")
    assert whatsapp_token_links.pending_token(TENANT) is None


def test_store_token_writes_ciphertext_only(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(meta_channel, "query", lambda sql: seen.append(sql) or "")
    encrypted = meta_channel.encrypt_secret(ACCESS_TOKEN)
    whatsapp_token_links.store_token(TENANT, LINK_ID, encrypted)
    sql = seen[0]
    assert encrypted.encode().hex() in sql
    assert ACCESS_TOKEN not in sql
    assert ACCESS_TOKEN.encode().hex() not in sql


def test_release_clears_the_claim_and_swallows_errors(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(meta_channel, "query", lambda sql: seen.append(sql) or "")
    whatsapp_token_links.release(TENANT, LINK_ID)
    assert "used_at=NULL" in seen[0]

    def boom(sql: str) -> str:
        raise RuntimeError("db down")

    monkeypatch.setattr(meta_channel, "query", boom)
    whatsapp_token_links.release(TENANT, LINK_ID)  # must not raise


def test_meta_channel_encrypt_helper_is_the_existing_fernet_scheme(monkeypatch):
    monkeypatch.delenv("META_TOKEN_ENCRYPTION_KEY", raising=False)
    with pytest.raises(HTTPException) as exc:
        meta_channel.encrypt_secret("x")
    assert exc.value.status_code == 503
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("META_TOKEN_ENCRYPTION_KEY", key)
    encrypted = meta_channel.encrypt_secret(ACCESS_TOKEN)
    assert ACCESS_TOKEN not in encrypted
    assert meta_channel.decrypt_secret(encrypted) == ACCESS_TOKEN
    # The ciphertext is what save_byo_binding stores in meta_channels.
    assert os.environ["META_TOKEN_ENCRYPTION_KEY"] == key
