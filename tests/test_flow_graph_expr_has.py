"""Run-2b expression additions: ``has`` and numeric strings for lte/gte."""
from __future__ import annotations

from src.flow.graph.expr import evaluate, validate_expression


def test_has_is_case_insensitive_substring_for_text():
    assert evaluate({"has": [{"$var": "note"}, "batal"]}, {"note": "Saya mau BATAL"})
    assert not evaluate({"has": [{"$var": "note"}, "ubah"]}, {"note": "Saya mau batal"})


def test_has_is_membership_for_lists():
    assert evaluate({"has": [{"$var": "options"}, "Batal"]}, {"options": ["Batal", "Tetap"]})
    assert not evaluate({"has": [{"$var": "options"}, "Batal"]}, {"options": ["Tetap"]})


def test_has_with_none_is_false_and_validates_as_two_operands():
    assert evaluate({"has": [{"$var": "missing"}, "x"]}, {}) is False
    validate_expression({"has": [{"$var": "note"}, "x"]})


def test_numeric_strings_keep_the_step_runtime_comparison():
    assert evaluate({"lte": [{"$var": "jawaban"}, "10"]}, {"jawaban": "4"}) is True
    assert evaluate({"gte": [{"$var": "jawaban"}, "10"]}, {"jawaban": "4"}) is False
    assert evaluate({"lte": [{"$var": "jawaban"}, "10"]}, {"jawaban": "empat"}) is False
