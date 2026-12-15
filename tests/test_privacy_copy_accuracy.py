"""Privacy/consent copy must match where the code actually stores keys."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOC = REPO_ROOT / "docs" / "setup" / "privacy-and-data.md"
DICTS = [
    REPO_ROOT / "web" / "lib" / "i18n" / "dictionaries" / "onboarding.en.ts",
    REPO_ROOT / "web" / "lib" / "i18n" / "dictionaries" / "onboarding.id.ts",
]


def test_consent_copy_describes_encrypted_model_and_speech_key_storage() -> None:
    for path in DICTS:
        text = path.read_text(encoding="utf-8")
        assert "not stored in the database" not in text, path
        assert "public.tenant_model_config.api_key_ciphertext" in text, path
        assert "public.tenant_voice_ai_configs.*_key_ciphertext" in text, path
        assert "MODEL_CONFIG_ENCRYPTION_KEY" in text, path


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
    # Every explicit `src/...` file or package path named in the doc exists.
    for rel in set(re.findall(r"`(src/[A-Za-z0-9_./-]+)`", doc)):
        path = REPO_ROOT / rel
        assert path.exists(), f"privacy doc names missing path {rel}"
