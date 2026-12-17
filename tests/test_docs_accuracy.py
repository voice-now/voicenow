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
    assert "no WhatsApp or AI Inbox consent gate or record" in doc


def test_consent_removal_docs_warn_about_irreversible_0016_and_scoped_wording() -> None:
    migration = (REPO_ROOT / "migrations" / "0016_drop_consents.sql").read_text(encoding="utf-8")
    assert "IRREVERSIBLE DATA REMOVAL" in migration
    assert "No archive or copy is retained by default" in migration
    assert "pg_dump" in migration
    assert "public.ai_inbox_consent_evidence" in migration

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "Upgrading from v1.0.x (irreversible consent removal)" in readme
    assert "permanently deletes" in readme
    assert "voicenow-pre-0016.dump" in readme
    assert "no WhatsApp" in readme and "AI Inbox consent gate or record" in readme
    assert "Broadcast draft" in readme
    assert "demo transcript capture" in readme

    deploy = (REPO_ROOT / "docs" / "deploy" / "README.md").read_text(encoding="utf-8")
    assert "Upgrading from v1.0.x (irreversible consent removal)" in deploy
    assert "voicenow-pre-0016.dump" in deploy
    for name in ("coolify.md", "railway.md", "render.md"):
        guide = (REPO_ROOT / "docs" / "deploy" / name).read_text(encoding="utf-8")
        assert "0016_drop_consents.sql" in guide, name
        assert "permanently deletes" in guide, name

    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "Upgrade note (irreversible data removal)" in changelog
    assert "voicenow-pre-0016.dump" in changelog
    assert "WhatsApp/AI Inbox consent records" in changelog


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
