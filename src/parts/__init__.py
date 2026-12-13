"""Implementation parts of the top-level domain facade modules.

Each subpackage holds the code behind one facade (``audit.py``, ``booking.py``,
``ticket.py``, ``ticket_wa.py``). The facade imports the parts in a fixed order
and re-exports every name, so ``from src.booking import load_profile`` and
``python -m src.booking --selftest`` keep working unchanged.
"""
