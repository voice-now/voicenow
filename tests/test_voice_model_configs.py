"""Encrypted multi-role Voice AI credentials: presets, storage, routes, runtime.

Every test is local and network-free. The Postgres boundary is replaced by an
in-memory row so the encryption, reuse/clear rules and the owner routes are
exercised without a database, and no test can reach a real provider.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src import model_credentials, voice_model_config as vmc

TENANT = "11111111-1111-1111-1111-111111111111"
OTHER_TENANT = "22222222-2222-2222-2222-222222222222"
OWNER = "33333333-3333-3333-3333-333333333333"
SECRET = "sk-voice-test-only-not-a-real-key-0001"
SECRET1 = "sk-voice-test-only-not-a-real-key-0001"
SECRET2 = "sk-voice-test-only-not-a-real-key-0002"

NOTE_KEYS = {
    "configured",
    "active",
    "stt",
    "tts",
    "llm_mode",
    "llm_provider_id",
    "llm_model",
    "llm_key_saved",
    "llm_key_hint",
    "updated_at",
}
CREDENTIAL_KEYS = {"provider_id", "model", "key_saved", "key_hint"}
CALL_KEYS = {
    "configured",
    "architecture",
    "whatsapp_call_enabled",
    "voice_call_enabled",
    "transport_ready",
    "media_bridge",
    "blocker",
    "realtime",
    "cascade",
    "updated_at",
}
REALTIME_KEYS = {"provider_id", "model", "voice", "key_saved", "key_hint"}
CASCADE_KEYS = {
    "llm_mode",
    "llm_provider_id",
    "llm_model",
    "llm_key_saved",
    "llm_key_hint",
    "stt_provider_id",
    "stt_model",
    "stt_key_saved",
    "stt_key_hint",
    "tts_provider_id",
    "tts_model",
    "tts_voice",
    "tts_key_saved",
    "tts_key_hint",
}


@pytest.fixture(autouse=True)
def _server_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only-jwt-secret-for-voice-derivation")
    monkeypatch.delenv("MODEL_CONFIG_ENCRYPTION_KEY", raising=False)


@pytest.fixture()
def store(monkeypatch):
    """In-memory replacement for both DB calls; keyed by (tenant, role)."""
    rows: dict[tuple[str, str], vmc.VoiceRow] = {}

    def _read(tenant_id: str, role: str):
        return rows.get((tenant_id, role))

    def _upsert(tenant_id: str, role: str, values: dict[str, Any], actor_id: str) -> None:
        stored = {name: values[name] for name in vmc._COLUMNS if name in values}
        rows[(tenant_id, role)] = vmc.VoiceRow(
            tenant_id=tenant_id,
            role=role,
            updated_at="2026-12-14T00:00:00Z",
            **stored,
        )

    monkeypatch.setattr(vmc, "_read_row", _read)
    monkeypatch.setattr(vmc, "_upsert_row", _upsert)
    return rows


def _note_payload(**overrides) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "role": "voice_note",
        "voice_note_enabled": True,
        "stt_provider_id": "bundled_whisper",
        "stt_model": "whisper-1",
        "tts_provider_id": "bundled_kokoro",
        "tts_model": "kokoro",
        "tts_voice": "af_heart",
        "llm_mode": "use_chat_model",
    }
    payload.update(overrides)
    return payload


def _save_note(role_store, **overrides):
    existing = vmc.load_row(TENANT, vmc.ROLE_VOICE_NOTE)
    values = vmc.prepare_values(vmc.ROLE_VOICE_NOTE, _note_payload(**overrides), existing)
    vmc.save_config(TENANT, vmc.ROLE_VOICE_NOTE, values, actor_id=OWNER)
    return values


# ---------------------------------------------------------------------------
# Presets: server-defined only, no URL leaks
# ---------------------------------------------------------------------------


def test_presets_are_server_defined_and_never_expose_a_url():
    presets = vmc.presets_public()
    assert {item["id"] for item in presets["stt"]} == {
        "bundled_whisper",
        "openai_stt",
        "gemini_stt",
    }
    assert {item["id"] for item in presets["tts"]} == {
        "bundled_kokoro",
        "openai_tts",
        "qwen_tts",
        "minimax_tts",
    }
    assert {item["id"] for item in presets["realtime"]} == {
        "openai_realtime",
        "gemini_live",
        "qwen_realtime",
    }
    assert {"use_chat_model", "bundled_ollama", "openai"} <= {
        item["id"] for item in presets["llm"]
    }
    serialized = json.dumps(presets).lower()
    assert "http://" not in serialized and "https://" not in serialized
    assert "wss://" not in serialized
    assert "api_key" not in serialized and "ciphertext" not in serialized
    for entry in presets["tts"] + presets["realtime"]:
        assert set(entry) == {"id", "requires_key", "default_model", "default_voice", "is_local"}
    for entry in presets["stt"] + presets["llm"]:
        assert set(entry) == {"id", "requires_key", "default_model", "is_local"}


def test_builtin_chat_presets_are_always_available_and_operator_profiles_are_gated(
    monkeypatch,
):
    builtins = {
        "bundled_ollama",
        "openai",
        "anthropic",
        "gemini",
        "opencode_go",
        "kimi_coding",
        "kimi_api",
        "minimax",
        "qwen",
        "deepseek",
    }
    ids = {item["id"] for item in vmc.presets_public()["llm"]}
    assert builtins | {"use_chat_model"} <= ids
    assert "local_voice_llm" not in ids

    monkeypatch.setenv(
        "MODEL_PROFILES",
        json.dumps(
            [
                {
                    "id": "local_voice_llm",
                    "label": "Local voice LLM",
                    "protocol": "openai_compat",
                    "base_url": "http://127.0.0.1:43125/v1",
                    "catalog": "openai_models",
                    "requires_key": False,
                    "allow_private_network": True,
                }
            ]
        ),
    )
    # The operator list is still behind the explicit rollout flag.
    assert "local_voice_llm" not in {
        item["id"] for item in vmc.presets_public()["llm"]
    }
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    assert "local_voice_llm" in {item["id"] for item in vmc.presets_public()["llm"]}


# ---------------------------------------------------------------------------
# Status snapshot: exact shared contract, honest transport
# ---------------------------------------------------------------------------


def test_status_snapshot_has_the_exact_shared_shape_and_no_secrets(store):
    _save_note(store, stt_provider_id="openai_stt", stt_api_key=SECRET1)
    payload = vmc.status_snapshot(TENANT)
    note = payload["voice_note"]
    call = payload["voice_call"]
    assert set(note) == NOTE_KEYS
    assert set(note["stt"]) == CREDENTIAL_KEYS
    assert set(note["tts"]) == CREDENTIAL_KEYS | {"voice"}
    assert set(call) == CALL_KEYS
    assert set(call["realtime"]) == REALTIME_KEYS
    assert set(call["cascade"]) == CASCADE_KEYS
    assert set(payload["presets"]) == {"stt", "tts", "realtime", "llm"}
    assert payload["storage_ready"] is True

    assert note["configured"] is True
    assert note["active"] is True
    assert note["stt"]["provider_id"] == "openai_stt"
    assert note["stt"]["key_saved"] is True
    assert note["stt"]["key_hint"] == "…0001"
    assert note["llm_mode"] == "use_chat_model"
    assert note["updated_at"] == "2026-12-14T00:00:00Z"

    assert call["transport_ready"] is False
    assert call["media_bridge"] == "not_implemented"
    assert call["blocker"] == "media_bridge_unavailable"

    serialized = json.dumps(payload)
    assert SECRET1 not in serialized
    assert "http://" not in serialized and "https://" not in serialized
    assert "ciphertext" not in serialized


def test_status_defaults_when_nothing_is_saved(store):
    payload = vmc.status_snapshot(TENANT)
    assert payload["voice_note"]["configured"] is False
    assert payload["voice_note"]["active"] is False
    assert payload["voice_note"]["stt"]["provider_id"] == ""
    assert payload["voice_note"]["llm_mode"] == "use_chat_model"
    assert payload["voice_call"]["architecture"] == "cascade"
    assert payload["voice_call"]["configured"] is False


def test_transport_readiness_is_read_dynamically_from_calling_status(monkeypatch, store):
    from src import meta_voice

    monkeypatch.setattr(
        meta_voice,
        "calling_status",
        lambda: {"proven": True, "media_bridge": "implemented"},
    )
    call = vmc.status_snapshot(TENANT)["voice_call"]
    assert call["transport_ready"] is True
    assert call["media_bridge"] == "implemented"
    assert call["blocker"] is None


def test_storage_ready_is_false_when_no_server_secret(monkeypatch, store):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("MODEL_CONFIG_ENCRYPTION_KEY", raising=False)
    assert vmc.status_snapshot(TENANT)["storage_ready"] is False


# ---------------------------------------------------------------------------
# Encryption, reuse and clearing
# ---------------------------------------------------------------------------


def test_keys_are_ciphertext_and_never_plaintext(store):
    values = _save_note(store, stt_provider_id="openai_stt", stt_api_key=SECRET1)
    ciphertext = values["stt_key_ciphertext"]
    assert ciphertext and SECRET1 not in ciphertext
    assert model_credentials.decrypt_secret(ciphertext) == SECRET1
    assert store[(TENANT, "voice_note")].stt_key_ciphertext == ciphertext


def test_saved_ciphertext_is_reused_only_for_the_same_provider(store):
    first = _save_note(store, stt_provider_id="openai_stt", stt_api_key=SECRET1)
    second = _save_note(store, stt_provider_id="openai_stt")
    assert second["stt_key_ciphertext"] == first["stt_key_ciphertext"]

    # A switched destination with a new key encrypts the new key, not the old one.
    switched = _save_note(store, stt_provider_id="openai_stt", stt_api_key=SECRET2)
    assert switched["stt_key_ciphertext"] != first["stt_key_ciphertext"]
    assert model_credentials.decrypt_secret(switched["stt_key_ciphertext"]) == SECRET2


def test_switching_to_a_keyless_provider_clears_the_old_ciphertext(store):
    _save_note(store, stt_provider_id="openai_stt", stt_api_key=SECRET1)
    values = _save_note(store, stt_provider_id="bundled_whisper")
    assert values["stt_key_ciphertext"] == ""
    assert store[(TENANT, "voice_note")].stt_key_ciphertext == ""


def test_switching_to_a_keyed_provider_without_a_key_is_refused(store):
    _save_note(store, stt_provider_id="bundled_whisper")
    with pytest.raises(vmc.VoiceConfigError) as caught:
        _save_note(store, stt_provider_id="openai_stt")
    assert caught.value.code == "key_required"


def test_storage_unavailable_never_falls_back_to_plaintext(monkeypatch, store):
    def _fail(*_args, **_kwargs):
        raise model_credentials.CredentialStorageError("no secret")

    monkeypatch.setattr(vmc.model_credentials, "encrypt_secret", _fail)
    with pytest.raises(vmc.VoiceConfigError) as caught:
        _save_note(store, stt_provider_id="openai_stt", stt_api_key=SECRET1)
    assert caught.value.code == "storage_unavailable"
    assert store == {}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        {"stt_provider_id": "not_a_preset"},
        {"stt_provider_id": "https://evil.example/v1"},
        {"stt_model": "bad model with spaces"},
        {"tts_voice": "bad/voice"},
        {"llm_mode": "something_else"},
        {"llm_mode": "custom", "llm_provider_id": "not_a_preset"},
    ],
)
def test_note_validation_refuses_before_any_write(store, overrides):
    with pytest.raises(vmc.VoiceConfigError):
        _save_note(store, **overrides)
    assert store == {}


def test_a_note_requires_both_stt_and_tts(store):
    payload = _note_payload()
    payload.pop("tts_provider_id")
    with pytest.raises(vmc.VoiceConfigError) as caught:
        vmc.prepare_values(vmc.ROLE_VOICE_NOTE, payload)
    assert caught.value.code == "unknown_provider"


def test_custom_llm_mode_persists_provider_and_ciphertext(store):
    values = _save_note(
        store,
        llm_mode="custom",
        llm_provider_id="openai",
        llm_model="gpt-4o-mini",
        llm_api_key=SECRET1,
    )
    assert values["llm_mode"] == "custom"
    assert values["llm_provider_id"] == "openai"
    assert model_credentials.decrypt_secret(values["llm_key_ciphertext"]) == SECRET1
    note = vmc.status_snapshot(TENANT)["voice_note"]
    assert note["llm_mode"] == "custom"
    assert note["llm_provider_id"] == "openai"
    assert note["llm_key_saved"] is True


def test_switching_back_to_use_chat_model_clears_the_llm_ciphertext(store):
    _save_note(
        store,
        llm_mode="custom",
        llm_provider_id="openai",
        llm_model="gpt-4o-mini",
        llm_api_key=SECRET1,
    )
    values = _save_note(store, llm_mode="use_chat_model")
    assert values["llm_provider_id"] == ""
    assert values["llm_model"] == ""
    assert values["llm_key_ciphertext"] == ""


def test_voice_call_speech_to_speech_requires_a_realtime_destination(store):
    with pytest.raises(vmc.VoiceConfigError):
        vmc.prepare_values(
            vmc.ROLE_VOICE_CALL,
            {
                "role": "voice_call",
                "architecture": "speech_to_speech",
                "whatsapp_call_enabled": True,
                "voice_call_enabled": False,
            },
        )


def test_voice_call_cascade_requires_stt_and_tts(store):
    payload = {
        "role": "voice_call",
        "architecture": "cascade",
        "whatsapp_call_enabled": True,
        "voice_call_enabled": True,
        "stt_provider_id": "bundled_whisper",
        "stt_model": "whisper-1",
    }
    with pytest.raises(vmc.VoiceConfigError) as caught:
        vmc.prepare_values(vmc.ROLE_VOICE_CALL, payload)
    assert caught.value.code == "incomplete_configuration"


def test_voice_call_optional_legs_keep_their_saved_destination(store):
    first = vmc.prepare_values(
        vmc.ROLE_VOICE_CALL,
        {
            "role": "voice_call",
            "architecture": "cascade",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": True,
            "stt_provider_id": "bundled_whisper",
            "stt_model": "whisper-1",
            "tts_provider_id": "bundled_kokoro",
            "tts_model": "kokoro",
            "tts_voice": "af_heart",
        },
    )
    vmc.save_config(TENANT, vmc.ROLE_VOICE_CALL, first, actor_id=OWNER)
    existing = vmc.load_row(TENANT, vmc.ROLE_VOICE_CALL)
    second = vmc.prepare_values(
        vmc.ROLE_VOICE_CALL,
        {
            "role": "voice_call",
            "architecture": "cascade",
            "whatsapp_call_enabled": False,
            "voice_call_enabled": False,
        },
        existing,
    )
    assert second["stt_provider_id"] == "bundled_whisper"
    assert second["tts_provider_id"] == "bundled_kokoro"
    assert second["tts_voice"] == "af_heart"


def test_voice_call_switch_to_cascade_without_legs_is_refused(store):
    first = vmc.prepare_values(
        vmc.ROLE_VOICE_CALL,
        {
            "role": "voice_call",
            "architecture": "speech_to_speech",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": True,
            "realtime_provider_id": "openai_realtime",
            "realtime_model": "gpt-4o-realtime-preview",
            "realtime_api_key": SECRET1,
        },
    )
    vmc.save_config(TENANT, vmc.ROLE_VOICE_CALL, first, actor_id=OWNER)
    existing = vmc.load_row(TENANT, vmc.ROLE_VOICE_CALL)
    with pytest.raises(vmc.VoiceConfigError) as caught:
        vmc.prepare_values(
            vmc.ROLE_VOICE_CALL,
            {
                "role": "voice_call",
                "architecture": "cascade",
                "whatsapp_call_enabled": True,
                "voice_call_enabled": True,
            },
            existing,
        )
    assert caught.value.code == "incomplete_configuration"


def test_voice_call_saves_encrypted_credentials_and_reports_flags(store):
    values = vmc.prepare_values(
        vmc.ROLE_VOICE_CALL,
        {
            "role": "voice_call",
            "architecture": "speech_to_speech",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": False,
            "realtime_provider_id": "openai_realtime",
            "realtime_model": "gpt-4o-realtime-preview",
            "realtime_voice": "alloy",
            "realtime_api_key": SECRET1,
        },
    )
    vmc.save_config(TENANT, vmc.ROLE_VOICE_CALL, values, actor_id=OWNER)
    call = vmc.status_snapshot(TENANT)["voice_call"]
    assert call["architecture"] == "speech_to_speech"
    assert call["configured"] is True
    assert call["whatsapp_call_enabled"] is True
    assert call["voice_call_enabled"] is False
    assert call["realtime"]["key_hint"] == "…0001"
    assert SECRET1 not in json.dumps(call)


def test_switching_realtime_destination_clears_its_ciphertext(store):
    base = {
        "role": "voice_call",
        "architecture": "speech_to_speech",
        "whatsapp_call_enabled": True,
        "voice_call_enabled": True,
        "realtime_model": "gpt-4o-realtime-preview",
    }
    first = vmc.prepare_values(
        vmc.ROLE_VOICE_CALL,
        {**base, "realtime_provider_id": "openai_realtime", "realtime_api_key": SECRET1},
    )
    vmc.save_config(TENANT, vmc.ROLE_VOICE_CALL, first, actor_id=OWNER)
    existing = vmc.load_row(TENANT, vmc.ROLE_VOICE_CALL)
    # gemini_live requires a key, so switching without one is refused...
    with pytest.raises(vmc.VoiceConfigError):
        vmc.prepare_values(
            vmc.ROLE_VOICE_CALL,
            {**base, "realtime_provider_id": "gemini_live"},
            existing,
        )
    # ...and switching with a new key never reuses the old ciphertext.
    second = vmc.prepare_values(
        vmc.ROLE_VOICE_CALL,
        {
            **base,
            "realtime_provider_id": "gemini_live",
            "realtime_model": "gemini-2.0-flash-live-001",
            "realtime_api_key": SECRET2,
        },
        existing,
    )
    assert second["realtime_key_ciphertext"] != first["realtime_key_ciphertext"]
    assert model_credentials.decrypt_secret(second["realtime_key_ciphertext"]) == SECRET2


# ---------------------------------------------------------------------------
# Runtime helper: operator env still wins
# ---------------------------------------------------------------------------


def _note_row(**overrides) -> vmc.VoiceRow:
    values: dict[str, Any] = {
        "tenant_id": TENANT,
        "role": "voice_note",
        "voice_note_enabled": True,
        "stt_provider_id": "bundled_whisper",
        "stt_model": "whisper-1",
        "tts_provider_id": "bundled_kokoro",
        "tts_model": "kokoro",
        "tts_voice": "af_heart",
        "llm_mode": "use_chat_model",
        "updated_at": "2026-12-14T00:00:00Z",
    }
    values.update(overrides)
    return vmc.VoiceRow(**values)


def test_voice_note_env_overlays_bundled_defaults(monkeypatch):
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: _note_row())
    env = {
        "STT_BASE_URL": "",
        "TTS_BASE_URL": "",
        "LLM_BASE_URL": "",
        "LLM_MODEL": "",
    }
    result = vmc.effective_voice_note_env(TENANT, environ=env)
    assert result["STT_BASE_URL"] == "http://stt:8080/v1"
    assert result["STT_MODEL"] == "whisper-1"
    assert result["TTS_BASE_URL"] == "http://tts:8880/v1"
    assert result["TTS_VOICE"] == "af_heart"
    # use_chat_model never touches the chat LLM environment.
    assert result["LLM_BASE_URL"] == ""
    assert env["STT_BASE_URL"] == ""


def test_operator_managed_speech_env_wins(monkeypatch):
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: _note_row())
    env = {
        "STT_BASE_URL": "https://operator-stt.example/v1",
        "TTS_BASE_URL": "http://tts:8880/v1",
        "LLM_BASE_URL": "http://ollama:11434/v1",
    }
    result = vmc.effective_voice_note_env(TENANT, environ=env)
    assert result["STT_BASE_URL"] == "https://operator-stt.example/v1"
    assert result["TTS_BASE_URL"] == "http://tts:8880/v1"
    assert result["TTS_MODEL"] == "kokoro"


def test_custom_voice_llm_overrides_only_a_non_operator_chat_env(monkeypatch):
    row = _note_row(
        llm_mode="custom",
        llm_provider_id="openai",
        llm_model="gpt-4o-mini",
        llm_key_ciphertext=model_credentials.encrypt_secret(SECRET1),
    )
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: row)
    bundled = {"LLM_BASE_URL": "http://ollama:11434/v1", "LLM_API_KEY": "ollama"}
    result = vmc.effective_voice_note_env(TENANT, environ=bundled)
    assert result["LLM_BASE_URL"] == "https://api.openai.com/v1"
    assert result["LLM_MODEL"] == "gpt-4o-mini"
    assert result["LLM_API_KEY"] == SECRET1
    assert result["LLM_PROVIDER"] == "openai_compat"

    operator = {"LLM_BASE_URL": "https://operator-llm.example/v1", "LLM_API_KEY": "op-key"}
    untouched = vmc.effective_voice_note_env(TENANT, environ=operator)
    assert untouched["LLM_BASE_URL"] == "https://operator-llm.example/v1"
    assert untouched.get("LLM_MODEL", "") == ""


def test_use_chat_model_keeps_a_saved_chat_destination(monkeypatch):
    """An explicit registry environ must not lose the saved chat model."""
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_CONFIG_ORIGIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: _note_row())
    monkeypatch.setattr(
        vmc.model_config,
        "effective_llm_env",
        lambda: {
            "LLM_BASE_URL": "https://saved-chat.example/v1",
            "LLM_API_KEY": "saved-chat-key",
            "LLM_MODEL": "saved-chat-model",
            "LLM_PROVIDER": "openai_compat",
        },
    )
    result = vmc.effective_voice_note_env(TENANT)
    assert result["LLM_BASE_URL"] == "https://saved-chat.example/v1"
    assert result["LLM_MODEL"] == "saved-chat-model"
    assert result["LLM_PROVIDER"] == "openai_compat"


def test_use_chat_model_keeps_a_saved_custom_chat_destination(monkeypatch):
    """A saved custom (URL-backed) chat destination is reused unchanged."""
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_CONFIG_ORIGIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: _note_row())
    monkeypatch.setattr(
        vmc.model_config,
        "effective_llm_env",
        lambda: {
            "LLM_BASE_URL": "https://custom.example/v1",
            "LLM_API_KEY": "custom-chat-key",
            "LLM_MODEL": "fixture-model",
            "LLM_PROVIDER": "anthropic_messages",
            "ANTHROPIC_VERSION": "2023-06-01",
        },
    )
    result = vmc.effective_voice_note_env(TENANT)
    assert result["LLM_BASE_URL"] == "https://custom.example/v1"
    assert result["LLM_PROVIDER"] == "anthropic_messages"
    assert result["ANTHROPIC_VERSION"] == "2023-06-01"


def test_custom_voice_llm_uses_the_builtin_anthropic_protocol(monkeypatch):
    row = _note_row(
        llm_mode="custom",
        llm_provider_id="anthropic",
        llm_model="claude-sonnet-4-5",
        llm_key_ciphertext=model_credentials.encrypt_secret(SECRET1),
    )
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: row)
    bundled = {"LLM_BASE_URL": "http://ollama:11434/v1", "LLM_API_KEY": "ollama"}
    result = vmc.effective_voice_note_env(TENANT, environ=bundled)
    assert result["LLM_BASE_URL"] == "https://api.anthropic.com"
    assert result["LLM_PROVIDER"] == "anthropic_messages"
    assert result["ANTHROPIC_VERSION"] == "2023-06-01"
    assert result["LLM_MODEL"] == "claude-sonnet-4-5"
    assert result["LLM_API_KEY"] == SECRET1


def test_effective_env_is_unchanged_without_a_saved_row(monkeypatch):
    monkeypatch.setattr(vmc, "load_row", lambda tenant_id, role: None)
    env = {"STT_BASE_URL": "", "TTS_BASE_URL": ""}
    assert vmc.effective_voice_note_env(TENANT, environ=env) == env


# ---------------------------------------------------------------------------
# Owner routes
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    import src.unified_server as us
    import src.unified_server_model_routes as routes

    routes.reset_rate_limits()
    yield TestClient(us.app)
    routes.reset_rate_limits()


def _as_owner(monkeypatch, *, role: str = "owner", tenant: str = TENANT) -> None:
    import src.unified_server_model_routes as routes
    from src.tenant_staff_access import StaffAccess

    monkeypatch.setattr(
        routes,
        "resolve_staff_access",
        lambda request: StaffAccess(tenant_id=tenant, user_id=OWNER, role=role),
    )


def test_voice_status_requires_the_owner(monkeypatch, client, store):
    _as_owner(monkeypatch, role="staff")
    assert client.get("/api/model/voice/status").status_code == 403
    _as_owner(monkeypatch, tenant=OTHER_TENANT)
    response = client.get("/api/model/voice/status")
    assert response.status_code == 200
    assert response.json()["voice_note"]["configured"] is False


def test_owner_saves_a_voice_note_and_gets_the_status_snapshot(monkeypatch, client, store):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/voice/save",
        json=_note_payload(stt_provider_id="openai_stt", stt_api_key=SECRET1),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload["voice_note"]) == NOTE_KEYS
    assert payload["voice_note"]["stt"]["provider_id"] == "openai_stt"
    assert payload["voice_note"]["stt"]["key_saved"] is True
    assert SECRET1 not in response.text
    assert payload["voice_call"]["transport_ready"] is False


def test_voice_save_refuses_extra_fields_and_never_echoes_the_key(monkeypatch, client, store):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/voice/save",
        json=_note_payload(api_key=SECRET1, callback_url="https://evil.example"),
    )
    assert response.status_code == 422
    assert SECRET1 not in response.text
    assert "evil.example" not in response.text
    assert store == {}


def test_voice_save_returns_a_bounded_error_for_unknown_presets(monkeypatch, client, store):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/voice/save",
        json=_note_payload(stt_provider_id="unknown_preset"),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unknown_provider"


def test_voice_save_rejects_an_invalid_role(monkeypatch, client, store):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/voice/save",
        json=_note_payload(role="admin"),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_role"


def test_owner_saves_a_voice_call_and_gets_honest_transport_status(
    monkeypatch, client, store
):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/voice/save",
        json={
            "role": "voice_call",
            "architecture": "cascade",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": False,
            "stt_provider_id": "bundled_whisper",
            "stt_model": "whisper-1",
            "tts_provider_id": "bundled_kokoro",
            "tts_model": "kokoro",
            "tts_voice": "af_heart",
        },
    )
    assert response.status_code == 200, response.text
    call = response.json()["voice_call"]
    assert set(call) == CALL_KEYS
    assert call["architecture"] == "cascade"
    assert call["configured"] is True
    assert call["whatsapp_call_enabled"] is True
    assert call["voice_call_enabled"] is False
    assert call["transport_ready"] is False
    assert call["media_bridge"] == "not_implemented"
    assert call["blocker"] == "media_bridge_unavailable"


def test_framework_422_on_the_voice_route_does_not_echo_the_key(monkeypatch, client, store):
    _as_owner(monkeypatch)
    response = client.post(
        "/api/model/voice/save",
        json=["not", "an", "object", SECRET],
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"
    assert SECRET not in response.text


def test_voice_status_reports_a_store_outage_without_fake_config(
    monkeypatch, client
):
    _as_owner(monkeypatch)

    def _fail(_tenant_id, _role):
        raise vmc.VoiceStoreError("unavailable")

    monkeypatch.setattr(vmc, "_read_row", _fail)
    assert client.get("/api/model/voice/status").status_code == 503


def test_voice_save_is_rate_limited(monkeypatch, client, store):
    _as_owner(monkeypatch)
    import src.unified_server_model_routes as routes

    monkeypatch.setitem(routes._RATE_LIMITS, "voice_save", 1)
    first = client.post("/api/model/voice/save", json=_note_payload())
    second = client.post("/api/model/voice/save", json=_note_payload())
    assert first.status_code == 200
    assert second.status_code == 429


# ---------------------------------------------------------------------------
# Audit boundary and migration
# ---------------------------------------------------------------------------


def test_new_voice_presets_are_complete():
    gemini = vmc.STT_PRESETS["gemini_stt"]
    assert gemini.requires_key is True
    assert gemini.default_model == "gemini-2.5-flash"
    assert gemini.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"

    minimax = vmc.TTS_PRESETS["minimax_tts"]
    assert minimax.requires_key is True
    assert minimax.default_model == "speech-2.8-hd"
    assert minimax.default_voice == "English_expressive_narrator"
    assert minimax.base_url == "https://api.minimax.io/v1"


def test_audit_middleware_treats_every_model_body_as_private():
    from src.parts.audit.middleware import _is_private_body_path

    source = (Path(__file__).resolve().parent.parent / "src" / "parts" / "audit" / "middleware.py").read_text()
    assert "/api/model/" in source
    for path in (
        "/api/model/voice/save",
        "/api/model/save",
        "/api/model/test",
        "/api/model/catalog",
    ):
        assert _is_private_body_path(path) is True
    assert _is_private_body_path("/api/settings/business") is False


def test_migration_0013_creates_the_role_table_with_ciphertext_only():
    sql = (
        Path(__file__).resolve().parent.parent
        / "migrations"
        / "0013_voice_ai_configs.sql"
    ).read_text()
    assert "create table if not exists public.tenant_voice_ai_configs" in sql
    assert "primary key (tenant_id, role)" in sql
    assert "role in ('voice_note', 'voice_call')" in sql
    assert "references public.tenants(id) on delete cascade" in sql
    for column in (
        "stt_key_ciphertext",
        "tts_key_ciphertext",
        "llm_key_ciphertext",
        "realtime_key_ciphertext",
    ):
        assert column in sql
    assert "enable row level security" in sql
    assert "revoke all on public.tenant_voice_ai_configs from anon" in sql
    assert "grant select, insert, update, delete on public.tenant_voice_ai_configs to service_role" in sql
    assert "api_key text" not in sql


def test_native_voice_call_reuses_matching_saved_chat_key_only(monkeypatch, client, store):
    """Step 2 voice save reuses a saved Qwen/OpenAI/Gemini chat key across roles, never cross-vendor."""
    from src import model_config

    saved_row = model_config.SavedConfig(
        tenant_id=TENANT,
        provider_id="qwen",
        model="qwen-plus",
        api_key_ciphertext=model_credentials.encrypt_secret(SECRET1),
    )
    monkeypatch.setattr(model_config, "load_saved_config", lambda **_kwargs: saved_row)

    _as_owner(monkeypatch)
    # Matching vendor (qwen -> qwen_realtime) succeeds without re-sending the key.
    qwen_resp = client.post(
        "/api/model/voice/save",
        json={
            "role": "voice_call",
            "architecture": "speech_to_speech",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": True,
            "llm_mode": "use_chat_model",
            "realtime_provider_id": "qwen_realtime",
            "realtime_model": "qwen2.5-omni-7b",
            "realtime_voice": "Cherry",
        },
    )
    assert qwen_resp.status_code == 200, qwen_resp.text
    assert store[(TENANT, "voice_call")].realtime_key_ciphertext == saved_row.api_key_ciphertext
    assert qwen_resp.json()["voice_call"]["realtime"]["key_saved"] is True

    # Different vendor (openai_realtime) must NEVER reuse the saved qwen key.
    openai_resp = client.post(
        "/api/model/voice/save",
        json={
            "role": "voice_call",
            "architecture": "speech_to_speech",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": True,
            "llm_mode": "use_chat_model",
            "realtime_provider_id": "openai_realtime",
            "realtime_model": "gpt-4o-realtime-preview",
        },
    )
    assert openai_resp.status_code == 422
    assert openai_resp.json()["detail"]["code"] == "key_required"

    # Different tenant must NEVER reuse the install row if tenant_id differs.
    _as_owner(monkeypatch, tenant=OTHER_TENANT)
    other_tenant_resp = client.post(
        "/api/model/voice/save",
        json={
            "role": "voice_call",
            "architecture": "speech_to_speech",
            "whatsapp_call_enabled": True,
            "voice_call_enabled": True,
            "llm_mode": "use_chat_model",
            "realtime_provider_id": "qwen_realtime",
            "realtime_model": "qwen2.5-omni-7b",
        },
    )
    assert other_tenant_resp.status_code == 422
    assert other_tenant_resp.json()["detail"]["code"] == "key_required"
