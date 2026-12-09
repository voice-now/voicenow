#!/usr/bin/env python3
"""Print a stable JSON lock of every route mounted on the unified app.

Usage::

    python scripts/check_route_table.py > /tmp/routes.json

The lock imports ``src.unified_server`` (module import only — nothing is
started, bound or called) and records one ``[method, path, name, status_code]``
row per mounted route, sorted so two runs can be compared with ``diff``.

``status_code`` is normalised to the code FastAPI/Starlette actually returns:
an unset status (``None``) means the framework default, 200.

Two properties make the output useful as a refactor guard:

* it resolves FastAPI's lazy router inclusions (``_IncludedRouter``) so a router
  that moves into another module still reports the same leaf routes;
* it is order-independent, so moving handlers between files cannot change it —
  while the registration *order* can still be compared with
  ``--include-order`` (route resolution in FastAPI is first-match-wins, so the
  order is part of the contract).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_STATUS = 200


def _flatten(routes):
    """Yield leaf routes, resolving FastAPI's lazy ``_IncludedRouter`` wrappers."""
    for route in routes:
        expand = getattr(route, "effective_candidates", None)
        if callable(expand):
            yield from _flatten(expand())
            continue
        yield route


def _status_code(route) -> int:
    code = getattr(route, "status_code", None)
    return DEFAULT_STATUS if code is None else int(code)


def _methods(route) -> list[str]:
    methods = getattr(route, "methods", None)
    if not methods:
        return ["*"]
    return sorted(str(method).upper() for method in methods)


def _path(route) -> str:
    return str(getattr(route, "path", "") or "")


def _name(route) -> str:
    return str(getattr(route, "name", "") or "")


def collect(app) -> list[list]:
    rows = []
    for route in _flatten(app.routes):
        for method in _methods(route):
            rows.append([method, _path(route), _name(route), _status_code(route)])
    return sorted(rows)


def registration_order(app) -> list[list]:
    rows = []
    for route in _flatten(app.routes):
        for method in _methods(route):
            rows.append([method, _path(route)])
    return rows


def load_app():
    """Import the app without starting anything."""
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from src import unified_server

    factory = getattr(unified_server, "create_app", None)
    if callable(factory):
        return factory()
    return unified_server.app


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--include-order",
        action="store_true",
        help="also print the registration order (path/method pairs, not sorted)",
    )
    args = parser.parse_args(argv[1:])
    app = load_app()
    lock = collect(app)
    if args.include_order:
        print(json.dumps({"routes": lock, "registration_order": registration_order(app)},
                         ensure_ascii=True, indent=2))
    else:
        print(json.dumps(lock, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
