"""Load split route source files into the namespace of their original module.

Four HTTP route modules (``src/unified_server_*_routes.py``) were split by
resource and verb so no module grows past a readable size.  The split files are
*source parts*, not submodules: :func:`load_parts` executes them into the facade
module's globals, so the module keeps exactly one namespace.

That matters for more than tidiness.  These four modules are monkeypatch seams:
callers and tests swap names on the module path itself, e.g.::

    monkeypatch.setattr(src.unified_server_flow_routes, "_tenant_row", fake)

A handler imported from a submodule would keep its own binding of
``_tenant_row`` and silently ignore that patch, changing behaviour under test
without changing a single line of handler code.  Executing the parts keeps every
name in the one dict the handlers actually read, so ``from src.x import y``,
patch targets, ``__module__``, and route registration order all stay exactly as
they were before the split.

A part may import names defined by an earlier part straight from the facade
module (``from src.unified_server_flow_routes import _tid``).  That works because
the facade is already in ``sys.modules`` while the parts load, and it keeps each
part statically checkable (no undefined names, no import-star).
"""
from __future__ import annotations

import os


def load_parts(namespace: dict, facade_file: str, directory: str, parts: tuple[str, ...]) -> None:
    """Execute ``parts`` (file stems in ``directory``) into ``namespace``.

    ``namespace`` is the facade module's ``globals()``: names defined by one part
    are visible to the next, exactly as if the old single file had been cut up.
    """
    base = os.path.join(os.path.dirname(os.path.abspath(facade_file)), directory)
    for stem in parts:
        path = os.path.join(base, f"{stem}.py")
        with open(path, "r", encoding="utf-8") as handle:
            source = handle.read()
        exec(compile(source, path, "exec"), namespace)  # noqa: S102 - see module docstring
