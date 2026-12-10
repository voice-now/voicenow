"""Closed, deterministic expression evaluator for graph conditions.

The expression language is a tiny JSON-shaped tree. It has no evaluator for
Python source: ``eval``/``exec`` are never used, attribute access and
subscripting do not exist, and calls are only the fixed arithmetic operators
listed in :data:`ARITHMETIC`. Everything else is rejected by name before a
single value is read from state.

Supported shapes::

    "text" | 1 | 2.5 | true | false | null
    {"$var": "name"}
    {"eq"|"neq"|"gt"|"gte"|"lt"|"lte": [left, right]}
    {"has": [container, item]}
    {"all_of"|"any_of"|"not": [expression, ...]}
    {"add"|"sub"|"mul"|"div": [left, right]}

``not`` is true when none of its operands is truthy; with the usual
single-element list that is plain negation.

Validation is iterative so a hostile document cannot exhaust the Python stack:
anything nested deeper than :data:`MAX_DEPTH` raises :class:`ExpressionError`
with a depth message. Evaluation only runs on an already validated tree, which
keeps the recursion bounded by that same limit.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

#: Maximum nesting depth of one expression. Deep enough for real flows, small
#: enough that recursive evaluation is safe on any interpreter.
MAX_DEPTH = 64

COMPARISONS: tuple[str, ...] = ("eq", "neq", "gt", "gte", "lt", "lte", "has")
LOGIC: tuple[str, ...] = ("all_of", "any_of", "not")
ARITHMETIC: tuple[str, ...] = ("add", "sub", "mul", "div")
OPERATORS: tuple[str, ...] = COMPARISONS + LOGIC + ARITHMETIC


class ExpressionError(ValueError):
    """The expression is malformed or cannot be evaluated against this state."""


def _quote(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value)
    return repr(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _unsupported(key: Any) -> ExpressionError:
    return ExpressionError(f"unsupported expression key: {_quote(key)}")


def validate_expression(expression: Any) -> None:
    """Reject anything outside the closed expression language.

    Raises :class:`ExpressionError` naming the offending key (or the depth /
    arity problem). Returns ``None`` when the tree is valid.
    """
    stack: list[tuple[Any, int]] = [(expression, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise ExpressionError(
                f"expression nesting exceeds the maximum depth of {MAX_DEPTH}"
            )
        if isinstance(node, dict):
            if len(node) != 1:
                for key in node:
                    if key != "$var" and key not in OPERATORS:
                        raise _unsupported(key)
                raise ExpressionError("expression object must have exactly one key")
            key, value = next(iter(node.items()))
            if key == "$var":
                if not isinstance(value, str) or not value:
                    raise ExpressionError(
                        '"$var" requires a non-empty variable name string'
                    )
                continue
            if key not in OPERATORS:
                raise _unsupported(key)
            if key in COMPARISONS or key in ARITHMETIC:
                if not isinstance(value, list) or len(value) != 2:
                    raise ExpressionError(
                        f"expression key {_quote(key)} requires a two-element list"
                    )
                if key == "div" and _is_number(value[1]) and value[1] == 0:
                    raise ExpressionError('expression "div" divides by zero')
                stack.append((value[0], depth + 1))
                stack.append((value[1], depth + 1))
                continue
            if not isinstance(value, list):
                raise ExpressionError(
                    f"expression key {_quote(key)} requires a list of expressions"
                )
            for item in value:
                stack.append((item, depth + 1))
            continue
        if isinstance(node, list):
            raise ExpressionError(
                "expression lists are only valid as operator operands"
            )


def evaluate(expression: Any, variables: Mapping[str, Any] | None) -> Any:
    """Evaluate a validated expression against ``variables``.

    Missing ``$var`` names resolve to ``None``. Anything the tree cannot
    compute raises :class:`ExpressionError` so callers can decide between
    "condition is false" and "write null plus a warning".
    """
    validate_expression(expression)
    scope: Mapping[str, Any] = variables if isinstance(variables, Mapping) else {}
    return _eval(expression, scope)


def _eval(node: Any, variables: Mapping[str, Any]) -> Any:
    if not isinstance(node, dict):
        return node
    key, value = next(iter(node.items()))
    if key == "$var":
        return variables.get(value)
    if key in COMPARISONS:
        left = _eval(value[0], variables)
        right = _eval(value[1], variables)
        return _compare(key, left, right)
    if key in LOGIC:
        outcomes = [_eval(item, variables) for item in value]
        if key == "all_of":
            return all(bool(outcome) for outcome in outcomes)
        if key == "any_of":
            return any(bool(outcome) for outcome in outcomes)
        return not any(bool(outcome) for outcome in outcomes)
    return _arithmetic(key, _eval(value[0], variables), _eval(value[1], variables))


def _compare(key: str, left: Any, right: Any) -> bool:
    if key == "eq":
        return bool(left == right)
    if key == "neq":
        return bool(left != right)
    if key == "has":
        return _has(left, right)
    numbers = _numeric_pair(left, right)
    if numbers is not None:
        first, second = numbers
        if key == "gt":
            return bool(first > second)
        if key == "gte":
            return bool(first >= second)
        if key == "lt":
            return bool(first < second)
        return bool(first <= second)
    try:
        if key == "gt":
            return bool(left > right)
        if key == "gte":
            return bool(left >= right)
        if key == "lt":
            return bool(left < right)
        return bool(left <= right)
    except TypeError as exc:
        raise ExpressionError(
            f"expression {_quote(key)} cannot compare "
            f"{type(left).__name__} with {type(right).__name__}"
        ) from exc


def _numeric_pair(left: Any, right: Any) -> tuple[float, float] | None:
    """Both values as floats when they look numeric, else ``None``."""
    if isinstance(left, bool) or isinstance(right, bool):
        return None
    if not isinstance(left, (int, float, str)):
        return None
    if not isinstance(right, (int, float, str)):
        return None
    try:
        return float(left), float(right)
    except (TypeError, ValueError):
        return None


def _has(container: Any, item: Any) -> bool:
    """Membership: substring for text, item in list for collections.

    Mirrors the step runtime's ``has`` operator, which lowercases both sides
    and asks whether the value occurs in the variable.
    """
    if isinstance(container, (list, tuple, set, frozenset)):
        return item in container
    if container is None or item is None:
        return False
    haystack = str(container).strip().lower()
    needle = str(item).strip().lower()
    return bool(needle) and needle in haystack


def _arithmetic(key: str, left: Any, right: Any) -> int | float:
    if not _is_number(left) or not _is_number(right):
        raise ExpressionError(
            f'expression "{key}" requires numbers, got '
            f"{type(left).__name__} and {type(right).__name__}"
        )
    if key == "add":
        return left + right
    if key == "sub":
        return left - right
    if key == "mul":
        return left * right
    if right == 0:
        raise ExpressionError('expression "div" divides by zero')
    return left / right


__all__ = [
    "ARITHMETIC",
    "COMPARISONS",
    "ExpressionError",
    "LOGIC",
    "MAX_DEPTH",
    "OPERATORS",
    "evaluate",
    "validate_expression",
]
