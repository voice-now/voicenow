"""Privacy copy must match where the code actually stores keys."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOC = REPO_ROOT / "docs" / "setup" / "privacy-and-data.md"
DICTS = [
    REPO_ROOT / "web" / "lib" / "i18n" / "dictionaries" / "onboarding.en.ts",
    REPO_ROOT / "web" / "lib" / "i18n" / "dictionaries" / "onboarding.id.ts",
]


def test_onboarding_copy_has_no_consent_section_or_stale_key_storage_claim() -> None:
    for path in DICTS:
        text = path.read_text(encoding="utf-8")
        assert "not stored in the database" not in text, path
        assert "inboxDisclosure:" not in text, path
        assert "consent: {" not in text, path


def test_privacy_doc_has_no_stale_key_storage_claim_or_missing_paths() -> None:
    doc = DOC.read_text(encoding="utf-8")
    assert "never stored in Postgres" not in doc
    assert "**not stored**" not in doc
    assert "public.tenant_model_config.api_key_ciphertext" in doc
    assert "public.tenant_voice_ai_configs.llm_key_ciphertext" in doc
    assert "migrations/0012_model_provider_config.sql" in doc
    assert "migrations/0013_voice_ai_configs.sql" in doc
    assert "src/meta_graph_setup.py" not in doc
    assert "src/policy_metadata.py" not in doc
    assert "src/meta_graph_setup/" in doc
    assert "src/policy_metadata/" in doc
    assert "public.consents" not in doc
    assert "ai_inbox_consent" not in doc
    assert "no WhatsApp or AI Inbox consent gate" in doc
    assert "public.broadcast_drafts" in doc
    assert "demo_transcript_consents" in doc
    assert "DEMO_TRANSCRIPT_CANDIDATE_ENABLED" in doc
    assert "broadcast contact-permission fields" in doc
    # Every explicit `src/...` file or package path named in the doc exists.
    for rel in set(re.findall(r"`(src/[A-Za-z0-9_./-]+)`", doc)):
        path = REPO_ROOT / rel
        assert path.exists(), f"privacy doc names missing path {rel}"
