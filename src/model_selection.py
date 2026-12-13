"""Owner-selection validation and effective configuration for one profile.

Kept out of the ``src.model_config`` facade; the facade keeps thin public
wrappers. These functions intentionally resolve the facade module at call time
so monkeypatched ``PRESETS``/``_profile_map`` and model-pattern seams still win.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.model_profiles import ProviderPreset

if TYPE_CHECKING:
    from src.model_config import EffectiveConfig


def validate_selection(
    provider_id: str,
    model: str,
    api_key: str | None,
    *,
    allow_missing_key: bool = False,
) -> tuple[ProviderPreset, str, str | None]:
    """Validate a browser selection without any network call.

    Returns ``(preset, model, normalised_key_or_None)``. Unknown destinations are
    refused *before* the caller can make an outbound request.
    """
    from src import model_config as mc

    preset = mc._profile_map().get(provider_id.strip())
    if preset is None or (preset.is_bundled and not mc.bundled_available()):
        raise mc.ModelSetupError("unknown_provider", "Choose one of the allowed providers.")
    cleaned_model = model.strip()
    if not mc.MODEL_PATTERN.fullmatch(cleaned_model):
        raise mc.ModelSetupError(
            "invalid_model",
            "Use a model name with letters, numbers, dots, slashes, colons or dashes.",
        )
    cleaned_key = (api_key or "").strip()
    if cleaned_key:
        if not mc.KEY_PATTERN.fullmatch(cleaned_key):
            raise mc.ModelSetupError(
                "invalid_key_format",
                "The API key contains characters that cannot be sent safely.",
            )
    elif preset.requires_key and not allow_missing_key:
        raise mc.ModelSetupError("key_required", "Enter an API key for this provider.")
    return preset, cleaned_model, (cleaned_key or None)


def resolution_for(
    preset: ProviderPreset,
    model: str,
    api_key: str | None,
    *,
    existing_key: str = "",
) -> "EffectiveConfig":
    """The exact destination that would be probed/saved. Server-defined URL only."""
    from src import model_config as mc

    key = api_key or existing_key or ("" if preset.requires_key else mc.BUNDLED_API_KEY)
    return mc.EffectiveConfig(
        source="saved",
        base_url=preset.base_url,
        api_key=key,
        model=model,
        provider=preset.protocol,
        provider_id=preset.id,
        api_version=preset.api_version,
        catalog=preset.catalog,
    )


__all__ = ["resolution_for", "validate_selection"]
