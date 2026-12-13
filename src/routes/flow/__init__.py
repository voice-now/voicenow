"""Flow route modules, composed by :mod:`src.unified_server_flow_routes`.

Each module owns one group of endpoints and attaches them to the shared
``router`` from :mod:`src.routes.flow.common` at import time.  The facade module
imports them in registration order, exactly as the old ``load_parts`` sequence
did, and re-exports every name so ``src.unified_server_flow_routes`` stays the
single public namespace (including its monkeypatch seams).
"""
