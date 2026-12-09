"""RAG ingest pipeline — upload → extract → chunk → embed → upsert.

Spec: 2000 chars overlap 256 (~512 tok), heading prefix, MarkdownHeaderTextSplitter,
sha256(body.strip()), embed batch 40 openai 512d, upsert on_conflict tenant_id,content_hash,
delete cascade, backfill.

Ponytail: reuse city, stdlib-first, no vector DB separate, no embed on voice path.

Split layout (``src/storage/parts/rag_ingest/``), loaded in this order by
``src/_source_parts.py``:

  config     ingest constants and the hash/strip/embed-client helpers
  vision     NR-13: PDF pages without text read through a vision model
  extract    ``extract_text``, ``extract_text_from_url`` and the SSRF-safe fetch
  quality    ONB-R2: the extraction-quality gate
  chunk      ``chunk_document``/``chunk_sections`` (FAQ-aware and legacy)
  index      embed batch, upsert/delete/backfill of rag_documents/rag_chunks
  selftest   the module selftest and CLI (``python -m src.storage.rag_ingest``)

The parts are executed into this module's namespace, not imported as
submodules, so ``from src.storage.rag_ingest import ...``, ``dir()`` and every
monkeypatched name on this path keep working unchanged.
"""

from __future__ import annotations

from src._source_parts import load_parts

load_parts(
    globals(),
    __file__,
    "parts/rag_ingest",
    ("config", "vision", "extract", "quality", "chunk", "index", "selftest"),
)

del load_parts
