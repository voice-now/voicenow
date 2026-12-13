"""Implementation parts of the :mod:`src.storage` facade modules.

Each subpackage holds the code behind one facade (``rag_ingest.py``,
``ticket_wa.py``). The facade imports the parts in a fixed order and re-exports
every name, so ``from src.storage.rag_ingest import extract_text`` keeps working.
"""
