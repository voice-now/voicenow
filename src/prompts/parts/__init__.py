"""Implementation parts of the :mod:`src.prompts` facade modules.

Each subpackage holds the code behind one facade (``compose.py``,
``knowledge.py``, ``tts.py``). The facade imports the parts in a fixed order and
re-exports every name, so ``from src.prompts.tts import normalize_for_tts`` and
``python -m src.prompts.tts`` keep working unchanged.
"""
