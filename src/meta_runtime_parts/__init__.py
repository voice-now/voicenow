"""Stateless channel runtime modules, composed by :mod:`src.meta_runtime`.

Each module owns one part of one inbound channel event (contracts, identity,
inbox, dispatch, calls, events and the batch entry point). The facade module
imports them in dependency order and re-exports every name, so
``src.meta_runtime`` stays the single public namespace (including its
monkeypatch seams: a call site that must honour a patch made on the facade reads
the name from ``src.meta_runtime`` at call time).
"""
