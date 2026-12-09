#!/usr/bin/env python3
"""Print a stable JSON lock of a module's importable surface.

Usage::

    python scripts/check_public_api.py src.retention > /tmp/api.json

The lock records, for every module-level name (public and private):

* ``callable`` — ``inspect.signature`` of the object (functions, classes,
  builtins); classes also list their non-dunder method signatures;
* ``module``   — the fully qualified name of an imported module (the
  module's own submodules are package structure, not surface, and are skipped);
* ``pattern``  — a ``re.Pattern`` (source + flags);
* ``value``    — JSON-serializable constants (tuples/sets normalised);
* ``dataclass`` — for a dataclass, one entry per field (``name``, ``type``
  string, ``default``, ``default_factory``) plus the ``frozen``/``eq``/
  ``order``/``repr``/``slots``/``unsafe_hash`` class flags, so a field reorder
  or a changed default cannot hide behind an unchanged ``__init__`` signature;
* ``opaque``   — anything else, recorded only by type name (no ``repr``, so
  the output never contains an address that changes between runs).

Dunder names are skipped: they are interpreter/module metadata, not API.
The output is deterministic (sorted keys, sorted names, no addresses: object
addresses leaking through a default's ``repr`` are masked), so two runs can be
compared with ``diff`` to prove an import surface did not change.
"""
from __future__ import annotations

import dataclasses
import importlib
import inspect
import json
import re
import sys
from pathlib import Path

DUNDER = ("__", "__")

# ``inspect.signature(dataclasses.field)`` embeds ``<... object at 0x...>``
# defaults. Mask the address so two runs of the same tree produce the same lock.
_ADDRESS = re.compile(r" at 0x[0-9a-fA-F]+")


def _is_dunder(name: str) -> bool:
    return len(name) > 4 and name.startswith(DUNDER[0]) and name.endswith(DUNDER[1])


def _signature(obj) -> str | None:
    try:
        return _ADDRESS.sub("", str(inspect.signature(obj)))
    except (TypeError, ValueError):  # builtins/extension types without a signature
        return None


def _dataclass_fields(cls) -> dict:
    """Field-level lock: name, type string, default, default_factory presence."""
    rows = []
    for item in dataclasses.fields(cls):
        default = (
            "<MISSING>"
            if item.default is dataclasses.MISSING
            else _ADDRESS.sub("", repr(item.default))
        )
        if item.default_factory is dataclasses.MISSING:
            factory = "<MISSING>"
        else:
            factory = f"<factory {getattr(item.default_factory, '__qualname__', '?')}>"
        rows.append(
            {
                "name": item.name,
                "type": _ADDRESS.sub("", str(item.type)),
                "default": default,
                "default_factory": factory,
            }
        )
    params = cls.__dataclass_params__
    return {
        "fields": rows,
        "frozen": params.frozen,
        "eq": params.eq,
        "order": params.order,
        "repr": params.repr,
        "slots": getattr(params, "slots", None),
        "unsafe_hash": params.unsafe_hash,
    }


def _json_value(value):
    """Return (True, normalised) when the value is safely serializable."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return True, value
    if isinstance(value, (list, tuple)):
        return True, [_json_value(item)[1] for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_json_value(item)[1] for item in value]
        return True, sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    if isinstance(value, dict):
        pairs = []
        for key, item in value.items():
            key_ok, norm_key = _json_value(key)
            item_ok, norm_item = _json_value(item)
            if not (key_ok and item_ok):
                return False, None
            try:
                hash(norm_key)
            except TypeError:
                # A dict keyed by a tuple (``audit.ROUTES``) normalises to a list,
                # which cannot be a dict key. Record the key as its JSON text so
                # the lock stays deterministic; hashable keys are unaffected.
                norm_key = json.dumps(norm_key, sort_keys=True)
            pairs.append([norm_key, norm_item])
        pairs.sort(key=lambda pair: json.dumps(pair[0], sort_keys=True))
        return True, dict(pairs)
    return False, None


def _describe(obj) -> dict:
    if inspect.ismodule(obj):
        return {"kind": "module", "name": getattr(obj, "__name__", None)}
    if isinstance(obj, re.Pattern):
        return {"kind": "pattern", "pattern": obj.pattern, "flags": obj.flags}
    if callable(obj):
        if inspect.isclass(obj):
            methods = {}
            for attr in sorted(dir(obj)):
                if _is_dunder(attr) or attr.startswith("__"):
                    continue
                try:
                    member = inspect.getattr_static(obj, attr)
                except AttributeError:
                    continue
                if isinstance(member, (staticmethod, classmethod)):
                    member = member.__func__
                if inspect.isfunction(member) or inspect.ismethod(member):
                    methods[attr] = _signature(member)
            described = {"kind": "class", "signature": _signature(obj), "methods": methods}
            if dataclasses.is_dataclass(obj):
                described["dataclass"] = _dataclass_fields(obj)
            return described
        return {"kind": "callable", "signature": _signature(obj)}
    ok, value = _json_value(obj)
    if ok:
        return {"kind": "value", "value": value}
    return {"kind": "opaque", "type": type(obj).__qualname__}


def collect(module_path: str) -> dict:
    root = str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    module = importlib.import_module(module_path)
    names = {}
    for name in sorted(dir(module)):
        if _is_dunder(name):
            continue
        try:
            obj = getattr(module, name)
        except Exception as exc:  # noqa: BLE001 - a broken attribute is part of the lock
            names[name] = {"kind": "unreadable", "error": type(exc).__name__}
            continue
        if inspect.ismodule(obj) and (obj.__name__ == module_path
                                      or obj.__name__.startswith(module_path + ".")):
            # A package's own submodules are structure, not importable surface:
            # splitting a module into a package must not change this lock.
            continue
        names[name] = _describe(obj)
    return {"module": module_path, "names": names, "count": len(names)}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(__file__).name} <module.path>", file=sys.stderr)
        return 2
    try:
        lock = collect(argv[1])
    except Exception as exc:  # noqa: BLE001 - report, never traceback into the lock
        print(f"cannot import {argv[1]}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(lock, ensure_ascii=True, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
