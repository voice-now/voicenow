"""WhatsApp Cloud API adapter modules, composed by :mod:`src.channels.whatsapp_meta`.

The facade owns the module constants, the monkeypatch seams and the public
namespace; the parts own the parsing helpers, the ingress/egress mixins and the
concrete adapter class. ``src.channels.whatsapp_meta`` imports them in order and
re-exports every name, so existing imports and patches keep resolving.
"""
