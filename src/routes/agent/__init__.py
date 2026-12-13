"""Agent route modules, composed by :mod:`src.unified_server_agent_routes`.

Each module owns one group of endpoints and attaches them to the shared
``router`` from :mod:`src.routes.agent.shared` at import time.  The facade module
imports them in registration order and re-exports every name, so
``src.unified_server_agent_routes`` stays the single public namespace.
"""
