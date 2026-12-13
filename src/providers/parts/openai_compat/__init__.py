"""OpenAI-compatible adapter modules, composed by :mod:`src.providers.openai_compat`.

``settings`` owns env/config, ``wire`` the SSE and payload format, ``deltas`` the
``LLMDelta``/typed-error mapping, ``provider`` the adapter itself and ``exports``
the declared ``__all__``. The facade imports them in order and re-exports every
name; ``request_timeout`` stays late-bound through the facade.
"""
