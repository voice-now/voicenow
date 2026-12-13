"""WhatsApp orchestrator modules, composed by :mod:`src.orchestrator.whatsapp`.

Each module owns one stage of one chat/voice turn (settings, contracts, mode,
data sources, turn pieces, Flow, LLM, voice and the reply entry point). The
facade imports them in dependency order and re-exports every name, so
``src.orchestrator.whatsapp`` stays the single public namespace. A stage that
must honour a patch made on the facade reads the name from
``src.orchestrator.whatsapp`` at call time.
"""
