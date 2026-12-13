"""Implementation parts of the :mod:`src.control_plane` facade modules.

Each subpackage holds the code behind one facade (``admin.py``, ``usage.py``).
The facade imports the parts in a fixed order and re-exports every name, so
``from src.control_plane.admin import require_admin`` keeps working.
"""
