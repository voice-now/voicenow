"""Anthropic Messages adapter modules, composed by :mod:`src.providers.anthropic_messages`.

``settings`` owns env/config validation, ``wire`` the Messages payload/SSE
format and status mapping, ``provider`` the adapter itself and ``exports`` the
declared ``__all__``. The facade imports them in order and re-exports every
name; ``_new_client`` stays late-bound through the facade so tests and callers
can patch it there.
"""
