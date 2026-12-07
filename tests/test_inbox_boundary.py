"""Boundary guard D-24: tidak ada DOM/Playwright/container di jalur kanal resmi.

Sejak D-24 transport WhatsApp Web (Playwright + profil QR) dihapus. Uji ini
menjaga agar core Human Inbox dan paket kanal tidak pernah mengimpor jalur legacy
itu lagi, dan memastikan modul transport lama benar-benar sudah hilang.
"""
from __future__ import annotations

import pathlib

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"

# Modul core jalur resmi yang wajib transport-agnostic (tanpa DOM/container).
CORE_MODULES = [
    "inbox_wa.py",
    "inbox_text.py",
    "meta_runtime.py",
    "meta_events.py",
    "meta_channel.py",
    "meta_voice.py",
    "meta_actions.py",
    "unified_server_meta_routes.py",
    "unified_server_inbox_routes.py",
    "channels/base.py",
    "channels/whatsapp_meta.py",
    "channels/messenger.py",
    "channels/instagram.py",
    "channels/tiktok.py",
    "channels/registry.py",
    "channels/gate.py",
]

FORBIDDEN_IN_CORE = [
    "page.evaluate(",
    "page.locator(",
    "page.keyboard",
    "page.wait_for_selector(",
    "document.",
    "window.require",
    "indexedDB",
    "data-testid=",
    "data-icon=",
    "#pane-side",
    "WAWebUserPrefs",
    "from playwright",
    "import playwright",
    "from src import wa_client",
    "from src.wa_client import",
    # Jembatan container & adapter QR yang dihapus D-24.
    "from src import tenant_bridge",
    "from src.tenant_bridge import",
    "tenant_bridge.call",
    "from src import inbox_waweb",
    "from src import inbox_binding",
    "from src import inbox_evidence",
    "from src import inbox_uat",
    "from src import inbox_brain",
    "from src import inbox_reconcile",
    "from src import wa_identity",
    "from src.omni_s2s import",
    # Jembatan container lama memakai root import. Sejak Step 1B
    # ``src.pipeline.turn`` adalah pipeline giliran model (STT→LLM→TTS) —
    # diizinkan lewat uji terpisah di bawah, bukan container per-tenant.
    "from src.pipeline import",
]


def _code_only(path: pathlib.Path) -> str:
    """Source tanpa komentar/docstring (selector di prosa bukan kode)."""
    import ast

    tree = ast.parse(path.read_text())
    lines = path.read_text().splitlines()
    drop: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                drop.update(range(body[0].lineno - 1, body[0].end_lineno))
    kept = []
    for i, line in enumerate(lines):
        if i in drop:
            continue
        stripped = line.strip()
        kept.append("" if stripped.startswith("#") else line)
    return "\n".join(kept)


def test_core_modules_do_not_know_dom_playwright_or_containers():
    violations = []
    for name in CORE_MODULES:
        path = SRC / name
        assert path.exists(), f"modul core hilang: {name}"
        source = _code_only(path)
        for needle in FORBIDDEN_IN_CORE:
            if needle in source:
                violations.append(f"{name}: {needle!r}")
    assert not violations, "transport/DOM/container bocor ke core: " + "; ".join(violations)


def test_legacy_web_transport_modules_are_gone():
    for name in ("inbox_waweb.py", "wa_client.py", "inbox_binding.py", "inbox_evidence.py",
                 "tenant_bridge.py", "omni_s2s.py", "chat_responder.py",
                 "channel_ownership.py"):
        assert not (SRC / name).exists(), f"{name} seharusnya sudah dihapus pada D-24"


def test_text_helpers_have_no_transport_imports():
    text = (SRC / "inbox_text.py").read_text()
    assert "playwright" not in text and "wa_client" not in text and "inbox_wa" not in text


def test_official_channel_package_has_single_graph_path():
    """Hanya adapter WhatsApp yang boleh berbicara ke Graph API."""
    graph_users = []
    for path in sorted((SRC / "channels").glob("*.py")):
        source = _code_only(path)
        if "graph.facebook.com" in source:
            graph_users.append(path.name)
    assert graph_users == ["whatsapp_meta.py"], graph_users


def test_pipeline_package_is_model_pipeline_not_legacy_bridge():
    """``src/pipeline`` sejak Step 1B hanya pipeline giliran model, bukan container.

    Modul core boleh memanggil ``src.pipeline.turn`` (STT→LLM→TTS). Bentuk impor
    lain dari paket itu tetap terlarang karena dulu dipakai sebagai jembatan
    container per-tenant yang sudah dihapus D-24.
    """
    allowed = ("from src.pipeline.turn import",)
    for name in CORE_MODULES:
        for line in _code_only(SRC / name).splitlines():
            if "src.pipeline" in line:
                assert any(part in line for part in allowed), f"{name}: {line.strip()}"
