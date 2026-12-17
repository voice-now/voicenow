"""Documentation claims pinned to the shipped code paths (BUG-5/BUG-11)."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_readme_matches_migrations_walkthrough_and_handoff_reasons() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "ai_seam_unavailable" not in readme
    assert "ai_provider_error" in readme
    assert "ai_orchestrator_timeout" in readme
    assert "0001 baseline → 0011" not in readme
    assert "0015" in readme and "0012_model_provider_config.sql" in readme
    assert "/start/model" in readme and "/start/whatsapp" in readme
    assert "job and voice, knowledge, agent flow, test,\n   publish, and connect WhatsApp" in readme
    assert "live voice calls are not implemented" in readme
    step4 = readme.split("4. **Connect your Meta business**")[1].split(
        "5. **Publish and test**"
    )[0]
    assert "guided wizard in `/setup`" in step4
    assert "Settings → Channels" in step4
    assert "guided wizard in `/connect`" not in step4
    assert "Channels & Meta" not in step4


def test_model_setup_doc_matches_the_always_open_step_and_skip_route() -> None:
    doc = (REPO_ROOT / "docs" / "setup" / "model-setup.md").read_text(encoding="utf-8")
    assert "step is skipped" not in doc
    assert "Skip for now" not in doc
    assert "always opens" in doc
    assert "Skip to WhatsApp" in doc and "/start/whatsapp" in doc
    assert "/start/consent` URL is a retired redirect" in doc
    assert "no consent gate or consent record" in doc


def test_agent_mcp_doc_names_required_classify_argument() -> None:
    doc = (REPO_ROOT / "docs" / "setup" / "agent-mcp.md").read_text(encoding="utf-8")
    row = next(line for line in doc.splitlines() if "`voicenow_classify_lead_intent`" in line)
    assert "requires `conversation_id`" in row
    assert "Verify\n   connection" in doc or "Verify connection" in doc


def test_onboarding_mcp_hints_cover_all_meta_trusted_clients() -> None:
    for name in ("onboarding.en.ts", "onboarding.id.ts"):
        text = (REPO_ROOT / "web" / "lib" / "i18n" / "dictionaries" / name).read_text(
            encoding="utf-8"
        )
        for phrase in ("ChatGPT", "Cursor"):
            assert phrase in text
        assert "Meta MCP only accepts Claude / Codex" not in text
        assert "Meta MCP hanya menerima Claude / Codex" not in text
