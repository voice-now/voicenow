"""Byte-for-byte lock on every rendered prompt in ``src/prompts``.

The fixture (``tests/golden/prompt_golden.json``) stores a sha256 per case from
``tests/prompt_golden_cases.py``. It was captured on the untouched
``refs/vn/merged3`` commit, so this test passing after a refactor is the proof
that no rule, no wording and no section order changed.

Regenerate deliberately (only for a committed prompt change) with::

    python scripts/regen_prompt_golden.py
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.prompt_golden_cases import render_all

FIXTURE = Path(__file__).resolve().parent / "golden" / "prompt_golden.json"


def _load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_golden_fixture_is_populated():
    fixture = _load_fixture()
    assert len(fixture) >= 600, "golden matrix shrank unexpectedly"
    assert any(case_id.startswith("system.id.") for case_id in fixture)
    assert any(case_id.startswith("tenant.id.") for case_id in fixture)
    assert any(case_id.startswith("template.contoh_dialog[id]") for case_id in fixture)


def test_prompt_rendering_matches_golden_hashes():
    expected = _load_fixture()
    actual = render_all()

    missing = sorted(set(expected) - set(actual))
    unexpected = sorted(set(actual) - set(expected))
    assert not missing, f"golden cases no longer rendered: {missing[:10]}"
    assert not unexpected, f"new prompt cases need a regenerated fixture: {unexpected[:10]}"

    mismatched = [
        (case_id, expected[case_id], actual[case_id])
        for case_id in sorted(expected)
        if expected[case_id] != actual[case_id]
    ]
    assert not mismatched, (
        "rendered prompt output changed for "
        f"{len(mismatched)} case(s); first: {mismatched[:3]}"
    )
