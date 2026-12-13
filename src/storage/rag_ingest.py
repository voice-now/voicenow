"""RAG ingest pipeline — upload → extract → chunk → embed → upsert.

Spec: 2000 chars overlap 256 (~512 tok), heading prefix, MarkdownHeaderTextSplitter,
sha256(body.strip()), embed batch 40 openai 512d, upsert on_conflict tenant_id,content_hash,
delete cascade, backfill.

Ponytail: reuse city, stdlib-first, no vector DB separate, no embed on voice path.

Split layout (``src/storage/parts/rag_ingest/``), imported in this order:

  config     ingest constants and the hash/strip/embed-client helpers
  vision     NR-13: PDF pages without text read through a vision model
  extract    ``extract_text``, ``extract_text_from_url`` and the SSRF-safe fetch
  quality    ONB-R2: the extraction-quality gate
  chunk      ``chunk_document``/``chunk_sections`` (FAQ-aware and legacy)
  index      embed batch, upsert/delete/backfill of rag_documents/rag_chunks
  selftest   the module selftest and CLI (``python -m src.storage.rag_ingest``)

Every name the parts define is re-exported here unchanged, so
``from src.storage.rag_ingest import ...`` and ``dir()`` keep working. This
module is also a monkeypatch seam (the upload-route tests swap
``extract_text_from_url``, ``_get_api_key`` and ``upsert_document`` on this
path), so the parts resolve those names through this module at call time.
"""

from __future__ import annotations

# config
from src.storage.parts.rag_ingest.config import (
    ALLOWED_EXTS,
    BLOCKED_EXTS,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    EMBED_BATCH,
    EMBED_DIMS,
    EMBED_MODEL,
    MAX_FILE_BYTES,
    _cached_embed_client,
    _get_api_key,
    _strip_html,
    _token_count,
    content_hash,
    embed_client,
)

# vision
from src.storage.parts.rag_ingest.vision import (
    _COVER_MAX_CHARS,
    _PAGE_MIN_CHARS,
    _VISION_ALL_RATIO,
    _VISION_PROMPT,
    _plain_lines,
    _vision_call,
    _vision_pages,
    _with_cover_context,
)

# extract
from src.storage.parts.rag_ingest.extract import (
    _FETCH_FAILED,
    _MAX_REDIRECTS,
    _fetch_public_url,
    _public_ips,
    extract_text,
    extract_text_from_url,
)

# quality
from src.storage.parts.rag_ingest.quality import (
    _BINARY_PDF_MARKERS,
    _looks_like_binary_extract,
    assess_extract_quality,
)

# chunk
from src.storage.parts.rag_ingest.chunk import (
    FAQ_MAX_CHARS,
    FAQ_MIN_CHARS,
    FAQ_OVERLAP_CHARS,
    _ABBREV_END,
    _A_LABEL,
    _LANG_WORDS,
    _Q_LABEL,
    _SENT_SPLIT,
    _chunk_faq,
    _chunk_lang,
    _hard_split,
    _join,
    _pack,
    _pieces,
    _split_markdown_sections,
    _units,
    chunk_document,
    chunk_sections,
)

# index
from src.storage.parts.rag_ingest.index import (
    _supabase_client,
    backfill_embeddings,
    delete_document,
    embed_texts,
    upsert_document,
)

# selftest
from src.storage.parts.rag_ingest.selftest import _selftest, main

__all__ = [
    "ALLOWED_EXTS",
    "BLOCKED_EXTS",
    "CHUNK_OVERLAP",
    "CHUNK_SIZE",
    "EMBED_BATCH",
    "EMBED_DIMS",
    "EMBED_MODEL",
    "FAQ_MAX_CHARS",
    "FAQ_MIN_CHARS",
    "FAQ_OVERLAP_CHARS",
    "MAX_FILE_BYTES",
    "_ABBREV_END",
    "_A_LABEL",
    "_BINARY_PDF_MARKERS",
    "_COVER_MAX_CHARS",
    "_FETCH_FAILED",
    "_LANG_WORDS",
    "_MAX_REDIRECTS",
    "_PAGE_MIN_CHARS",
    "_Q_LABEL",
    "_SENT_SPLIT",
    "_VISION_ALL_RATIO",
    "_VISION_PROMPT",
    "_cached_embed_client",
    "_chunk_faq",
    "_chunk_lang",
    "_fetch_public_url",
    "_get_api_key",
    "_hard_split",
    "_join",
    "_looks_like_binary_extract",
    "_pack",
    "_pieces",
    "_plain_lines",
    "_public_ips",
    "_selftest",
    "_split_markdown_sections",
    "_strip_html",
    "_supabase_client",
    "_token_count",
    "_units",
    "_vision_call",
    "_vision_pages",
    "_with_cover_context",
    "assess_extract_quality",
    "backfill_embeddings",
    "chunk_document",
    "chunk_sections",
    "content_hash",
    "delete_document",
    "embed_client",
    "embed_texts",
    "extract_text",
    "extract_text_from_url",
    "main",
    "upsert_document",
]

if __name__ == "__main__":  # python -m src.storage.rag_ingest --selftest
    raise SystemExit(main())
