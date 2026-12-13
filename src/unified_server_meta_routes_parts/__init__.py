"""Meta route modules, composed by :mod:`src.unified_server_meta_routes`.

Each module owns one group of endpoints and attaches them to the shared
``router`` from :mod:`src.unified_server_meta_routes_parts.common` at import
time.  The facade module imports them in registration order and re-exports every
name, so ``src.unified_server_meta_routes`` stays the single public namespace
(including its monkeypatch seams).
"""
