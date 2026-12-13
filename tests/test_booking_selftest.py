"""Regression tests for ``python -m src.booking --selftest`` on a fresh clone.

``data/knowledge.yaml`` is gitignored, so a clean checkout has no demo KB. The
selftest used to read that file implicitly: with no KB the pax availability
check falls back to the profile options, so a 12-guest request looked
"available" and the selftest aborted. The fix binds a deterministic KB fixture
for the duration of the run; these tests pin the fresh-clone pass plus the
environment/DB-path restore that makes the selftest safe inside pytest.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from src import booking, storage
from src.prompts import knowledge

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_PROFILES = REPO_ROOT / "data" / "profiles"


@pytest.fixture()
def fresh_clone(tmp_path, monkeypatch):
    """A repo-like cwd: data/profiles exists, data/knowledge.yaml does not."""
    (tmp_path / "data").mkdir()
    shutil.copytree(REPO_PROFILES, tmp_path / "data" / "profiles")
    assert not (tmp_path / "data" / "knowledge.yaml").exists()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DEMO_KNOWLEDGE_PATH", raising=False)
    return tmp_path


@pytest.mark.parametrize("entrypoint", ["_selftest", "main"])
def test_selftest_passes_without_repo_knowledge_yaml(fresh_clone, capsys, entrypoint):
    result = booking.main(["--selftest"]) if entrypoint == "main" else booking._selftest()
    captured = capsys.readouterr()
    assert result == 0
    assert "[booking] ALL ASSERTIONS PASSED" in captured.out
    # A "knowledge file not found" warning here means the fixture was not bound.
    assert "knowledge file not found" not in captured.err
    # The selftest must not seed the repo's gitignored KB as a side effect.
    assert not (fresh_clone / "data" / "knowledge.yaml").exists()


def test_selftest_restores_env_and_db_path(fresh_clone, tmp_path, monkeypatch):
    baseline_db = tmp_path / "baseline.db"
    baseline_kb = tmp_path / "baseline-knowledge.yaml"
    baseline_kb.write_text("identity:\n  name: Baseline\n", encoding="utf-8")
    monkeypatch.setenv("VOICE_AGENT_DB", str(baseline_db))
    monkeypatch.setenv("DEMO_KNOWLEDGE_PATH", str(baseline_kb))
    monkeypatch.setattr(storage.connections, "DB_PATH", baseline_db)
    monkeypatch.setattr(knowledge, "DEFAULT_PATH", baseline_kb)

    assert booking._selftest() == 0

    assert os.environ["VOICE_AGENT_DB"] == str(baseline_db)
    assert os.environ["DEMO_KNOWLEDGE_PATH"] == str(baseline_kb)
    assert storage.DB_PATH == baseline_db
    assert knowledge.DEFAULT_PATH == baseline_kb


def test_selftest_ignores_a_live_repo_knowledge_yaml(fresh_clone):
    """A developer's data/knowledge.yaml must not change the selftest result."""
    live_kb = fresh_clone / "data" / "knowledge.yaml"
    original = "identity:\n  name: Live\n"  # schema-invalid on purpose
    live_kb.write_text(original, encoding="utf-8")

    assert booking._selftest() == 0

    assert live_kb.read_text(encoding="utf-8") == original


def test_selftest_restores_state_when_an_assertion_fails(fresh_clone, tmp_path, monkeypatch):
    baseline_db = tmp_path / "baseline.db"
    before_kb_path = knowledge.DEFAULT_PATH
    monkeypatch.delenv("DEMO_KNOWLEDGE_PATH", raising=False)
    monkeypatch.setenv("VOICE_AGENT_DB", str(baseline_db))
    monkeypatch.setattr(storage.connections, "DB_PATH", baseline_db)
    # Break the "gate must not write" assertion to exercise the finally path.
    monkeypatch.setattr("src.parts.booking.selftest._booking_rows", lambda db: 1)

    with pytest.raises(AssertionError):
        booking._selftest()

    assert os.environ["VOICE_AGENT_DB"] == str(baseline_db)
    assert "DEMO_KNOWLEDGE_PATH" not in os.environ
    assert storage.DB_PATH == baseline_db
    assert knowledge.DEFAULT_PATH == before_kb_path
