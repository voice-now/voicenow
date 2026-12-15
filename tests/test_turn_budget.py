"""Standalone orchestrator turn budgets for local CPU models."""

from __future__ import annotations

import src.orchestrator.whatsapp as orch


def test_hosted_default_keeps_the_fast_budget(monkeypatch):
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("AGENT_TEXT_BUDGET_S", raising=False)
    monkeypatch.delenv("AGENT_VOICE_BUDGET_S", raising=False)
    assert orch.turn_budget_s(True) == 20.0
    assert orch.turn_budget_s(False) == 40.0


def test_local_ollama_gets_a_cpu_safe_budget(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://ollama:11434/v1")
    monkeypatch.delenv("AGENT_TEXT_BUDGET_S", raising=False)
    monkeypatch.delenv("AGENT_VOICE_BUDGET_S", raising=False)
    assert orch.turn_budget_s(True) == 180.0
    assert orch.turn_budget_s(False) == 240.0


def test_explicit_env_budget_wins_even_for_local(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("AGENT_TEXT_BUDGET_S", "15")
    assert orch.turn_budget_s(True) == 15.0


def test_monkeypatched_facade_budget_wins_for_tests(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://ollama:11434/v1")
    monkeypatch.delenv("AGENT_TEXT_BUDGET_S", raising=False)
    monkeypatch.setattr(orch, "TEXT_BUDGET_S", 0.01)
    assert orch.turn_budget_s(True) == 0.01
