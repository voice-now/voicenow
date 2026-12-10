"""The closed expression evaluator: every operator and every rejection."""
from __future__ import annotations

import pytest

from src.flow.graph.expr import (
    MAX_DEPTH,
    ExpressionError,
    evaluate,
    validate_expression,
)


def test_literals_evaluate_to_themselves():
    for literal in ("text", "", 0, 1, -2.5, True, False, None):
        assert evaluate(literal, {}) == literal


def test_variable_lookup_and_missing_variable_is_null():
    assert evaluate({"$var": "tier"}, {"tier": "gold"}) == "gold"
    assert evaluate({"$var": "missing"}, {"tier": "gold"}) is None
    assert evaluate({"$var": "missing"}, None) is None


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ({"eq": [2, 2]}, True),
        ({"eq": [2, 3]}, False),
        ({"neq": [2, 3]}, True),
        ({"neq": [2, 2]}, False),
        ({"gt": [3, 2]}, True),
        ({"gt": [2, 3]}, False),
        ({"gte": [2, 2]}, True),
        ({"lt": [1, 2]}, True),
        ({"lte": [2, 2]}, True),
        ({"gt": ["b", "a"]}, True),
        ({"eq": [{"$var": "tier"}, "gold"]}, True),
    ],
)
def test_comparisons(expression, expected):
    variables = {"tier": "gold"}
    assert evaluate(expression, variables) is expected


def test_logic_operators():
    assert evaluate(
        {"all_of": [{"eq": [1, 1]}, {"gt": [2, 1]}]}, {}
    ) is True
    assert evaluate({"all_of": [{"eq": [1, 1]}, {"gt": [0, 1]}]}, {}) is False
    assert evaluate({"any_of": [{"eq": [1, 2]}, {"gt": [2, 1]}]}, {}) is True
    assert evaluate({"any_of": [{"eq": [1, 2]}, {"gt": [0, 1]}]}, {}) is False
    assert evaluate({"not": [{"eq": [1, 2]}]}, {}) is True
    assert evaluate({"not": [{"eq": [1, 1]}]}, {}) is False
    # With several operands, not is true only when none is truthy.
    assert evaluate({"not": [False, {"eq": [1, 2]}]}, {}) is True
    assert evaluate({"not": [False, {"eq": [1, 1]}]}, {}) is False


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ({"add": [2, 3]}, 5),
        ({"sub": [5, 3]}, 2),
        ({"mul": [4, 2.5]}, 10.0),
        ({"div": [5, 2]}, 2.5),
        ({"add": [{"$var": "n"}, 1]}, 42),
    ],
)
def test_arithmetic(expression, expected):
    assert evaluate(expression, {"n": 41}) == expected


def test_nested_expression_evaluates():
    expression = {
        "all_of": [
            {"eq": [{"$var": "tier"}, "gold"]},
            {"gt": [{"add": [{"$var": "visits"}, 1]}, 2]},
            {"not": [{"eq": [{"$var": "blocked"}, True]}]},
        ]
    }
    variables = {"tier": "gold", "visits": 2, "blocked": False}
    assert evaluate(expression, variables) is True


@pytest.mark.parametrize(
    ("expression", "offending"),
    [
        ({"call": ["lookup_order"]}, "call"),
        ({"$attr": "tier"}, "$attr"),
        ({"$index": 0}, "$index"),
        ({"all_of": [{"eq": [1, 1]}, {"call": []}]}, "call"),
        ({"eq": [{"all_of": [{"call": []}]}, 1]}, "call"),
        ({"eq": [1, 1], "call": []}, "call"),
    ],
)
def test_unknown_keys_are_rejected_by_name_at_any_depth(expression, offending):
    with pytest.raises(ExpressionError) as excinfo:
        validate_expression(expression)
    message = str(excinfo.value)
    assert "unsupported expression key" in message
    assert f'"{offending}"' in message


def test_ten_thousand_deep_nesting_is_a_depth_error_not_a_stack_crash():
    expression: object = True
    for _ in range(10_000):
        expression = {"not": [expression]}
    with pytest.raises(ExpressionError, match="depth"):
        validate_expression(expression)


def test_depth_below_the_limit_is_accepted():
    expression: object = 1
    for _ in range(MAX_DEPTH // 2):
        expression = {"not": [expression]}
    assert evaluate(expression, {}) in (True, False)


def test_div_by_zero_is_a_validation_error():
    with pytest.raises(ExpressionError, match="divides by zero"):
        validate_expression({"div": [1, 0]})
    with pytest.raises(ExpressionError, match="divides by zero"):
        evaluate({"div": [1, 0]}, {})


def test_runtime_div_by_zero_raises_expression_error():
    with pytest.raises(ExpressionError, match="divides by zero"):
        evaluate({"div": [1, {"$var": "zero"}]}, {"zero": 0})


def test_incomparable_values_raise_expression_error():
    with pytest.raises(ExpressionError, match="cannot compare"):
        evaluate({"gt": ["text", 1]}, {})


@pytest.mark.parametrize(
    "expression",
    [
        {"eq": [1]},
        {"gt": [1, 2, 3]},
        {"all_of": {"eq": [1, 1]}},
        {"div": [1]},
        {"$var": 3},
        {"$var": ""},
        [1, 2],
    ],
)
def test_malformed_expressions_are_rejected(expression):
    with pytest.raises(ExpressionError):
        validate_expression(expression)


def test_arithmetic_rejects_non_numbers_at_runtime():
    with pytest.raises(ExpressionError, match="requires numbers"):
        evaluate({"add": ["a", 1]}, {})
