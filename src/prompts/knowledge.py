"""Load structured YAML knowledge + render sections to prompt text.

B2B-07: schema vertikal-netral — `identity / offerings / policies /faq`.
Satu offering wajib {id, name}; field opsional {pax, price, pool, desc}
disisipkan ke teks hanya bila ada, jadi villa, restoran, atau klinik
semuanya lewat schema yang sama tanpa key kamar-spesifik.

Split layout (``src/prompts/parts/knowledge/``), loaded in this order by
``src/_source_parts.py``:

  store      path resolution, draft scope, schema validation, ``load_yaml``
  sections   ``render_section`` and the offerings/policies/FAQ/legal/payment text
  info       the INFO INTI block for the S2S prompt
  selftest   the module selftest run by ``python -m src.prompts.knowledge``

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.prompts.knowledge import ...``, ``dir()`` and the
``DEFAULT_PATH`` monkeypatch seam keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/knowledge",
    ("store", "sections", "info", "selftest"),
)

del load_parts
