"""Advanced model-profile flag, parser and resolver compatibility.

No network: these tests exercise configuration parsing and the resolver's
legacy/advanced boundaries. Runtime/save fixtures live in
``test_model_profile_runtime.py``.
"""

from __future__ import annotations

import json

import pytest

from src import install_checks, model_config, model_credentials
from src.model_profiles import (
    ProfileConfigError,
    advanced_profiles_enabled,
    parse_operator_profiles,
    profile_config_error,
)
from src.providers.base import ProviderNotConfigured
from src.providers.registry import ProviderRegistry, reset_registry

TENANT = "11111111-1111-1111-1111-111111111111"
SECRET_KEY = "sk-profile-test-only-0001"


def _profiles(*items: dict) -> str:
    return json.dumps(list(items))


def _local_profile(**overrides) -> dict:
    profile = {
        "id": "local_vllm",
        "label": "Local vLLM",
        "protocol": "openai_compat",
        "base_url": "http://127.0.0.1:43123/v1",
        "catalog": "openai_models",
        "requires_key": False,
        "allow_private_network": True,
    }
    profile.update(overrides)
    return profile


def _saved(provider_id: str = "openai", model: str = "gpt-4o-mini") -> model_config.SavedConfig:
    return model_config.SavedConfig(
        tenant_id=TENANT,
        provider_id=provider_id,
        model=model,
        api_key_ciphertext=model_credentials.encrypt_secret(SECRET_KEY),
        verified_at="2026-12-13T00:00:00Z",
    )


@pytest.fixture(autouse=True)
def _clean_profile_env(monkeypatch):
    for name in (
        "MODEL_ADVANCED_PROFILES",
        "MODEL_PROFILES",
        "LLM_BASE_URL",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LLM_PROVIDER",
        "LLM_CONFIG_ORIGIN",
        "ANTHROPIC_VERSION",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JWT_SECRET", "test-only-jwt-secret-for-derivation")
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()
    install_checks.reset_model_check_cache()
    reset_registry()
    yield
    model_config.invalidate_config_cache()
    model_config.reset_probe_cache()
    install_checks.reset_model_check_cache()
    reset_registry()


BUILTIN_PRESET_IDS = [
    "openai",
    "anthropic",
    "gemini",
    "opencode_go",
    "kimi_coding",
    "kimi_api",
    "minimax",
    "qwen",
    "deepseek",
    "bundled_ollama",
    "custom_openai",
    "custom_anthropic",
]


def test_flag_is_off_by_default_and_builtin_presets_are_available(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setenv("LLM_API_KEY", model_config.BUNDLED_API_KEY)
    monkeypatch.setenv("LLM_MODEL", model_config.BUNDLED_MODEL)
    monkeypatch.setattr(model_config, "load_saved_config", lambda **kwargs: None)

    assert advanced_profiles_enabled() is False
    public = model_config.presets()
    assert [item["id"] for item in public] == BUILTIN_PRESET_IDS
    assert all("base_url" not in item for item in public)
    custom = {item["id"]: item for item in public}
    assert custom["custom_openai"]["is_custom"] is True
    assert custom["custom_anthropic"]["is_custom"] is True
    assert custom["openai"]["is_custom"] is False
    assert model_config.effective_config().source == "bundled"

    # The official Anthropic destination is a built-in, not an advanced profile.
    preset, model, key = model_config.validate_selection(
        "anthropic", "claude-sonnet-4-5", SECRET_KEY
    )
    assert preset.protocol == "anthropic_messages"
    assert preset.catalog == "anthropic_models"
    assert preset.api_version == "2023-06-01"
    assert model == "claude-sonnet-4-5"
    assert key == SECRET_KEY

    # A custom template has no server URL: the browser must supply one.
    with pytest.raises(model_config.ModelSetupError) as custom_error:
        model_config.validate_selection("custom_openai", "fixture-model", SECRET_KEY)
    assert custom_error.value.code == "invalid_base_url"

    # A fixed built-in may never receive a browser-supplied destination.
    with pytest.raises(model_config.ModelSetupError) as fixed_error:
        model_config.validate_selection(
            "openai",
            "gpt-4o-mini",
            SECRET_KEY,
            base_url="https://evil.example/v1",
        )
    assert fixed_error.value.code == "invalid_request"


def test_flag_on_exposes_official_anthropic_and_operator_profiles(monkeypatch):
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    monkeypatch.setenv(
        "MODEL_PROFILES",
        _profiles(
            _local_profile(),
            _local_profile(
                id="local_anthropic",
                label="Local Anthropic",
                protocol="anthropic_messages",
                base_url="http://127.0.0.1:43124",
                catalog="anthropic_models",
                requires_key=True,
            ),
        ),
    )
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)

    public = {item["id"]: item for item in model_config.presets()}
    assert {"bundled_ollama", "openai", "anthropic", "local_vllm", "local_anthropic"} <= set(public)
    assert public["anthropic"]["protocol"] == "anthropic_messages"
    assert public["anthropic"]["default_model"] == "claude-sonnet-4-5"
    assert public["local_anthropic"]["protocol"] == "anthropic_messages"
    assert all("base_url" not in item for item in public.values())

    preset, model, key = model_config.validate_selection(
        "local_anthropic", "fixture-claude", SECRET_KEY
    )
    assert preset.id == "local_anthropic"
    assert model == "fixture-claude"
    assert key == SECRET_KEY

    official, official_model, official_key = model_config.validate_selection(
        "anthropic", "fixture-model", SECRET_KEY
    )
    assert official.id == "anthropic"
    assert official.protocol == "anthropic_messages"
    assert official_model == "fixture-model"
    assert official_key == SECRET_KEY


@pytest.mark.parametrize(
    "raw",
    [
        "{not-json",
        json.dumps({"id": "local"}),
        _profiles(_local_profile(), _local_profile()),
        _profiles(_local_profile(id="anthropic")),
        _profiles(_local_profile(id="Upper")),
        _profiles(_local_profile(id="x" * 41)),
        _profiles(_local_profile(label="")),
        _profiles(_local_profile(base_url="")),
        _profiles(_local_profile(protocol="gemini")),
        _profiles(_local_profile(base_url="http://example.com/v1")),
        _profiles(_local_profile(base_url="http://10.0.0.5/v1", allow_private_network=False)),
        _profiles(_local_profile(base_url="http://169.254.169.254/v1")),
        _profiles(_local_profile(base_url="https://user:pass@example.com/v1")),
        _profiles(_local_profile(base_url="https://example.com/v1?x=1")),
        _profiles(_local_profile(base_url="https://example.com/v1#frag")),
        _profiles(
            _local_profile(
                protocol="anthropic_messages",
                base_url="https://example.com/v1/messages",
                catalog="anthropic_models",
            )
        ),
        _profiles(_local_profile(base_url="https://example.com/v1/chat/completions")),
        _profiles(_local_profile(catalog="anthropic_models")),
        _profiles(_local_profile(catalog="bogus")),
        _profiles(_local_profile(extra_field=True)),
        _profiles(
            _local_profile(
                protocol="anthropic_messages",
                base_url="https://example.com",
                catalog="anthropic_models",
                api_version="not-a-date",
            )
        ),
        _profiles(_local_profile(api_version="2026-10-21")),
    ],
)
def test_invalid_operator_profile_configs_are_refused(raw):
    with pytest.raises(ProfileConfigError):
        parse_operator_profiles(raw)


def test_trusted_private_profile_requires_explicit_opt_in():
    without = _local_profile(allow_private_network=False)
    with pytest.raises(ProfileConfigError):
        parse_operator_profiles(_profiles(without))

    parsed = parse_operator_profiles(_profiles(_local_profile()))
    assert parsed["local_vllm"].base_url == "http://127.0.0.1:43123/v1"

    metadata = _local_profile(base_url="http://169.254.169.254/v1", allow_private_network=True)
    with pytest.raises(ProfileConfigError):
        parse_operator_profiles(_profiles(metadata))


def test_bad_operator_list_is_refused_but_official_anthropic_remains(monkeypatch):
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    monkeypatch.setenv("MODEL_PROFILES", "{not-json")
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)

    ids = [item["id"] for item in model_config.presets()]
    assert "anthropic" in ids
    assert "local_vllm" not in ids
    assert profile_config_error() is not None
    with pytest.raises(model_config.ModelSetupError):
        model_config.validate_selection("local_vllm", "m", None)


def test_flag_off_ignores_a_bad_operator_list(monkeypatch):
    monkeypatch.setenv("MODEL_PROFILES", "{not-json")
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    assert profile_config_error() is None
    assert [item["id"] for item in model_config.presets()] == BUILTIN_PRESET_IDS


def test_operator_profiles_remain_gated_while_builtins_do_not(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setenv("MODEL_PROFILES", _profiles(_local_profile()))

    ids = {item["id"] for item in model_config.presets()}
    assert "local_vllm" not in ids
    assert {"openai", "anthropic", "gemini", "deepseek"} <= ids
    with pytest.raises(model_config.ModelSetupError):
        model_config.validate_selection("local_vllm", "m", None)

    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    assert "local_vllm" in {item["id"] for item in model_config.presets()}


def test_saved_builtin_presets_resolve_to_their_native_protocols(monkeypatch):
    from src.providers.anthropic_messages import AnthropicMessagesProvider
    from src.providers.openai_compat import OpenAICompatProvider
    from src.providers.registry import ProviderRegistry, reset_registry

    monkeypatch.setattr(
        model_config,
        "load_saved_config",
        lambda **kwargs: _saved(provider_id="anthropic", model="claude-sonnet-4-5"),
    )
    anthropic = model_config.effective_config()
    assert anthropic.source == "saved"
    assert anthropic.provider_id == "anthropic"
    assert anthropic.provider == "anthropic_messages"
    assert anthropic.base_url == "https://api.anthropic.com"
    assert anthropic.api_version == "2023-06-01"
    assert anthropic.catalog == "anthropic_models"
    overlay = model_config.effective_llm_env({})
    assert overlay["LLM_PROVIDER"] == "anthropic_messages"
    assert overlay["ANTHROPIC_VERSION"] == "2023-06-01"

    reset_registry()
    provider = ProviderRegistry().resolve("llm")
    assert isinstance(provider, AnthropicMessagesProvider)
    assert provider.config().model == "claude-sonnet-4-5"
    assert provider.config().api_version == "2023-06-01"

    monkeypatch.setattr(
        model_config,
        "load_saved_config",
        lambda **kwargs: _saved(provider_id="deepseek", model="deepseek-chat"),
    )
    reset_registry()
    resolved = ProviderRegistry().resolve("llm")
    assert isinstance(resolved, OpenAICompatProvider)
    assert resolved.config().base_url == "https://api.deepseek.com/v1"
    reset_registry()


def test_saved_legacy_row_keeps_openai_protocol_and_overlay(monkeypatch):
    monkeypatch.setattr(model_config, "load_saved_config", lambda **kwargs: _saved())
    config = model_config.effective_config()
    assert config.source == "saved"
    assert config.provider == model_config.ADAPTER
    assert config.provider_id == "openai"
    assert config.base_url == "https://api.openai.com/v1"

    overlay = model_config.effective_llm_env({})
    assert overlay["LLM_PROVIDER"] == "openai_compat"
    assert overlay["LLM_MODEL"] == "gpt-4o-mini"
    assert overlay["LLM_API_KEY"] == SECRET_KEY


@pytest.mark.parametrize("flag", [None, "1"])
def test_saved_removed_profile_is_explicit_and_never_falls_back(monkeypatch, flag):
    if flag:
        monkeypatch.setenv("MODEL_ADVANCED_PROFILES", flag)
    monkeypatch.setenv("LLM_BASE_URL", model_config.BUNDLED_BASE_URL)
    monkeypatch.setenv("LLM_MODEL", model_config.BUNDLED_MODEL)
    monkeypatch.setattr(
        model_config,
        "load_saved_config",
        lambda **kwargs: _saved(provider_id="removed_profile"),
    )

    config = model_config.effective_config()
    assert config.source == "saved_unavailable"
    assert config.base_url == ""
    assert config.model == "gpt-4o-mini"
    assert model_config.readiness(config).state == model_config.STATE_SAVED_PROFILE_UNAVAILABLE

    overlay = model_config.effective_llm_env({})
    assert overlay["LLM_PROVIDER"] == "__saved_profile_unavailable__"
    with pytest.raises(ProviderNotConfigured):
        ProviderRegistry().resolve("llm")


def test_operator_env_still_wins_over_an_advanced_saved_row(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://operator.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "operator-key")
    monkeypatch.setenv("LLM_MODEL", "operator-model")
    monkeypatch.setenv("MODEL_ADVANCED_PROFILES", "1")
    monkeypatch.setenv("MODEL_PROFILES", _profiles(_local_profile()))
    monkeypatch.setattr(model_config, "load_saved_config", lambda **kwargs: _saved("local_vllm"))

    config = model_config.effective_config()
    assert config.source == "operator"
    assert config.base_url == "https://operator.example/v1"
    env = {"LLM_BASE_URL": "https://operator.example/v1"}
    assert model_config.effective_llm_env(env) is env


def test_store_outage_serves_last_known_saved_row_and_is_explicit(monkeypatch):
    monkeypatch.setattr(model_config, "_read_install_row", lambda: (TENANT, _saved()))
    model_config.invalidate_config_cache()
    assert model_config.load_saved_config(refresh=True) is not None

    def _fail():
        raise RuntimeError("store down")

    monkeypatch.setattr(model_config, "_read_install_row", _fail)
    stale = model_config.load_saved_config(refresh=True)
    assert stale is not None
    assert stale.provider_id == "openai"

    config = model_config.effective_config()
    assert config.source == "saved"
    assert config.store_degraded is True
    assert model_config.store_degraded() is True


def test_store_outage_without_a_cached_row_is_visible(monkeypatch):
    def _fail():
        raise RuntimeError("store down")

    monkeypatch.setattr(model_config, "_read_install_row", _fail)
    model_config.invalidate_config_cache()
    config = model_config.effective_config()
    assert config.source in ("bundled", "none")
    assert config.store_degraded is True


def test_probe_outage_does_not_change_the_selected_provider(monkeypatch):
    monkeypatch.setattr(model_config, "load_saved_config", lambda **kwargs: _saved())
    config = model_config.effective_config()
    assert config.source == "saved"

    monkeypatch.setattr(
        model_config,
        "probe",
        lambda *args, **kwargs: model_config.Readiness(
            state=model_config.STATE_UNREACHABLE,
            provider=model_config.ADAPTER,
            configured_model="gpt-4o-mini",
            reason=model_config.REASON_UNREACHABLE,
        ),
    )
    result = model_config.readiness(config)
    assert result.state == model_config.STATE_UNREACHABLE
    assert model_config.effective_config().source == "saved"
    assert model_config.effective_llm_env({})["LLM_PROVIDER"] == "openai_compat"


def test_probe_refuses_non_http_catalog_urls():
    result = model_config.probe("file:///etc/passwd", "k", "m")
    assert result.state == model_config.STATE_UNREACHABLE
