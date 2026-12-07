# src/unified_server_knowledge_routes.py
"""Knowledge routes — extracted from unified_server (B2B-07 versioned writes).

Endpoints: GET/PUT /api/knowledge, POST /api/knowledge/preview,
GET /api/knowledge/versions/{version}, GET /api/profiles/{vertical}
Helpers: _version_files, _list_versions, _write_versioned, _validate_kb_text
Lock: _KB_PREVIEW_LOCK — skema NNNN.yaml dipertahankan verbatim.
"""
from __future__ import annotations
import sys

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from src.web_admin_auth import _require_admin

router = APIRouter()

# Fallback paths (dipakai bila unified_server belum ter-load; helper runtime
# memilih unified_server.KNOWLEDGE_PATH bila ada — agar monkeypatch test
# `monkeypatch.setattr(unified_server, \"KNOWLEDGE_PATH\", ...)` tetap tembus).
_FALLBACK_KNOWLEDGE_PATH = Path(__file__).resolve().parent.parent / "data" / "knowledge.yaml"
_FALLBACK_KNOWLEDGE_VERSIONS_DIR = Path(__file__).resolve().parent.parent / "data" / "knowledge_versions"


def _knowledge_path() -> Path:
    try:
        import src.unified_server as _us  # deferred — hindari circular import saat load

        rp = getattr(_us, "resolve_knowledge_path", None)
        if callable(rp):
            p = rp()
            if isinstance(p, Path):
                return p
        p = getattr(_us, "KNOWLEDGE_PATH", None)
        if isinstance(p, Path):
            return p
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)
    return _FALLBACK_KNOWLEDGE_PATH


def _knowledge_versions_dir() -> Path:
    try:
        import src.unified_server as _us

        p = getattr(_us, "KNOWLEDGE_VERSIONS_DIR", None)
        if isinstance(p, Path):
            return p
    except Exception as e:
        print(f"[server] suppressed exception: {e}", file=sys.stderr)
    return _FALLBACK_KNOWLEDGE_VERSIONS_DIR


# Re-export for external imports (tests that inspect module constants)
KNOWLEDGE_PATH = _FALLBACK_KNOWLEDGE_PATH
KNOWLEDGE_VERSIONS_DIR = _FALLBACK_KNOWLEDGE_VERSIONS_DIR


def _version_files() -> list[Path]:
    d = _knowledge_versions_dir()
    if not d.is_dir():
        return []
    return sorted(d.glob("[0-9][0-9][0-9][0-9].yaml"))


def _list_versions() -> list[int]:
    return [int(p.stem) for p in _version_files()]


def _write_versioned(yaml_text: str) -> int:
    """Tulis snapshot NNNN.yaml bertambah (bukan overwrite) + current atomik.

    KB-01: logika pindah ke src.kb_versioned.write_versioned (dibagi dengan
    jalur re-render roll-out di provision). Path tetap dari resolver runtime.
    """
    from src.kb_versioned import write_versioned

    return write_versioned(_knowledge_path(), _knowledge_versions_dir(), yaml_text)


@router.get("/api/knowledge")
def knowledge_get() -> dict:
    import yaml as _yaml

    from src.prompts import build_system_prompt
    from src.prompts.intent_router import ALWAYS_ON
    from src.prompts.sections import SECTIONS

    kp = _knowledge_path()
    km = kp.read_text() if kp.exists() else ""
    versions = _list_versions()
    version: int | None = None
    if km:
        try:
            parsed = _yaml.safe_load(km) or {}
            version = parsed.get("version") if isinstance(parsed, dict) else None
            version = version or None
        except _yaml.YAMLError:
            version = None  # yaml rusak — jangan 500, tetap sajikan isinya
    if version is None and versions:
        version = versions[-1]
    return {
        "knowledge_yaml": km,
        "system_prompt": build_system_prompt(),
        "version": version,
        "versions": versions,
        # PR-2 T5: metadata section untuk chips read-only di /knowledge.
        "sections": [
            {"name": name, "always_on": name in ALWAYS_ON}
            for name, _ in SECTIONS
        ],
    }


def _validate_kb_text(text: str) -> None:
    """Validasi teks KB startup-grade (PUT /api/knowledge). Raise 400 bila invalid."""
    import os
    import tempfile

    import yaml as _yaml
    from src.prompts.knowledge import load_yaml

    fd, tmp_path = tempfile.mkstemp(suffix=".yaml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        load_yaml(tmp_path)
    except (ValueError, FileNotFoundError, _yaml.YAMLError) as e:
        raise HTTPException(status_code=400, detail=f"invalid yaml: {e}")
    finally:
        os.unlink(tmp_path)


# UI-A10: tidak ada lagi lock/swap global — indeks NNNN.yaml hanya dipakai PUT.
# Preview memakai knowledge.draft_scope (ContextVar request-local).


@router.post("/api/knowledge/preview", dependencies=[Depends(_require_admin)])
def knowledge_preview(payload: dict) -> dict:
    """PR-2 T5: render prompt dari teks KB yang BELUM disimpan (live preview).

    Body: {knowledge_yaml: str, intent?: str}. Tanpa efek samping ke disk
    maupun ke path global — komposisi lewat `draft_scope` (request-local),
    jadi panggilan live yang berjalan bersamaan selalu membaca KB live.
    """
    import yaml as _yaml

    from src.prompts import build_system_prompt, selected_section_names
    from src.prompts import knowledge as knowledge_mod
    from src.prompts.intent_router import _INTENT_SECTIONS

    text = payload.get("knowledge_yaml")
    if not isinstance(text, str):
        raise HTTPException(status_code=422, detail="knowledge_yaml must be a string")
    intent = payload.get("intent") or "default"
    if intent != "default" and intent not in _INTENT_SECTIONS:
        raise HTTPException(status_code=400, detail=f"unknown intent: {intent}")

    try:
        data = _yaml.safe_load(text) or {}
    except _yaml.YAMLError as e:
        raise HTTPException(status_code=400, detail=f"invalid yaml: {e}")
    try:
        knowledge_mod._validate(data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"invalid yaml: {e}")
    with knowledge_mod.draft_scope(data):
        prompt = build_system_prompt(intent)
        sections = selected_section_names(intent)
    return {
        "system_prompt": prompt,
        "sections": sections,
        "chars": len(prompt),
    }


@router.get("/api/knowledge/versions/{version:int}", dependencies=[Depends(_require_admin)])
def knowledge_version_get(version: int) -> dict:
    """PR-2 T5: teks snapshot versi N untuk restore (restore = PUT teks ini)."""
    kvd = _knowledge_versions_dir()
    path = kvd / f"{version:04d}.yaml"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"version not found: {version}")
    versions = _list_versions()
    return {
        "knowledge_yaml": path.read_text(encoding="utf-8"),
        "version": version,
        "is_current": bool(versions) and version == versions[-1],
    }


@router.get("/api/profiles/{vertical}")
def profiles_get(vertical: str) -> dict:
    """MT-7: wrap src.booking.load_profile — slots + availability + prompt_layer."""
    from src.booking import load_profile

    try:
        return load_profile(vertical)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"profile not found: {vertical}")
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/api/knowledge", dependencies=[Depends(_require_admin)])
def knowledge_put(payload: dict) -> dict:
    version: int | None = None
    if "knowledge_yaml" in payload:
        # Validate before write — startup-grade check.
        _validate_kb_text(payload["knowledge_yaml"])
        version = _write_versioned(payload["knowledge_yaml"])
    return {"ok": True, "version": version}
