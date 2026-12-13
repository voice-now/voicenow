"""Agent routes — voice catalogue (INT-05).

Imported by :mod:`src.unified_server_agent_routes`; see the package docstring of
:mod:`src.routes.agent` for the split layout.
"""
from __future__ import annotations

import sys
from typing import Any

from fastapi import Request

from src.routes.agent.shared import DEFAULT_AGENT_MODEL, router


# ---------- voices catalog (INT-05) -------------------------------------------
async def _catalog_voices() -> list[dict[str, Any]]:
    """Voice catalogue from the bound TTS provider, or an empty list.

    The core binds no TTS adapter by default; deployments register a local or
    external provider and the dashboard lists whatever ``voices()`` reports.
    """
    try:
        from src.providers.registry import get_registry

        provider = get_registry().resolve_or_none("tts")
        rows = provider.voices() if provider is not None else []
    except Exception as e:  # noqa: BLE001 - the dashboard stays up without a catalogue
        print(f"[voices] provider catalogue unavailable: {e}", file=sys.stderr)
        return []
    voices: list[dict[str, Any]] = []
    for spec in rows or []:
        vid = str(getattr(spec, "id", "") or "").strip()
        if not vid:
            continue
        voices.append({
            "id": vid,
            "label": vid,
            "provider": str(getattr(provider, "name", "tts")),
            "model": DEFAULT_AGENT_MODEL,
            "default": False,
            "gender": "",
            "lang": str(getattr(spec, "language", "en") or "en"),
            "languages": [str(getattr(spec, "language", "en") or "en")],
        })
    return voices


@router.get("/api/voices")
async def list_voices(request: Request):
    voices = await _catalog_voices()
    return {"voices": voices, "count": len(voices), "source": "provider_voices"}
