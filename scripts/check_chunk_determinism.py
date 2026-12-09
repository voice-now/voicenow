#!/usr/bin/env python3
"""Print a stable JSON lock of the chunk boundaries produced for fixed inputs.

Usage::

    PYTHONPATH=<tree> python scripts/check_chunk_determinism.py > /tmp/chunks.json

Why: chunking decides retrieval results, so a refactor that only moves code
must not shift a single boundary. The lock records, per fixture and per chunk,
the emitted order, the heading path, the body length, the content hash and the
token estimate. Two runs of the same tree must be identical, and the pre-split
and post-split trees must print the same bytes.

The three fixtures are held in this file (short, long, unicode) so the input
bytes never depend on the repository state. Both chunk profiles are exercised
("faq" and "legacy"), and the long fixture runs as plain text and as markdown,
because ``chunk_document`` has a separate markdown-section path.

The script imports ``src.storage.rag_ingest`` from the tree it lives in, so
running it from a worktree lock that worktree.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.storage.rag_ingest import chunk_document  # noqa: E402

SHORT = "Jam buka: Senin-Jumat 09.00-17.00. Harga Rp 350.000 per malam."

# Long fixture: repeated fixed paragraphs, FAQ pairs and a heading, built from
# constants only (no clock, no randomness, no file reads).
_FAQ_BLOCK = (
    "Q: Berapa harga villa untuk dua orang?\n"
    "A: Mulai Rp 1.500.000 per malam, termasuk sarapan dan antar-jemput bandara "
    "dari Denpasar. Batal gratis sampai tujuh hari sebelum menginap.\n"
)
_PROSE_BLOCK = (
    "Nasi Campur Bali disajikan dengan ayam betutu, sate lilit, sayur urap, "
    "dan sambal matah. Menu ini tersedia setiap hari dari pukul 10.00 sampai "
    "22.00 WITA, kecuali hari raya Nyepi. Harga sudah termasuk pajak dan "
    "layanan sepuluh persen. Tersedia pilihan vegetarian dan bebas gluten "
    "untuk semua tamu yang memintanya saat memesan meja.\n"
)
_MARKDOWN_HEAD = "# Kebijakan Villa\n\n"
_MARKDOWN_SUB = "## Pembatalan\n\n"

LONG = (_FAQ_BLOCK * 6) + _PROSE_BLOCK * 6 + _MARKDOWN_HEAD + _PROSE_BLOCK + _MARKDOWN_SUB + _FAQ_BLOCK * 3
LONG_MD = _MARKDOWN_HEAD + _PROSE_BLOCK * 2 + _MARKDOWN_SUB + _FAQ_BLOCK * 4 + "### Check-in\n\n" + _PROSE_BLOCK * 2

# Unicode fixture: PDF ligatures (normalised by NFKC), curly punctuation, an
# entity-encoded word, emoji and a combining mark.
UNICODE = (
    "no artiﬁcial ingredients, coconut ﬂakes, café crème — "
    "you&rsquo;re in paradise & A&ccedil;a&iacute;. "
    "Harga Rp 1.500.000,00 per malam untuk 2 orang. ☕️ Ça va? "
    "Kombinasi a\u0301 dan ﬁ/ﬂ/ﬀ harus stabil."
)

FIXTURES = (
    ("short", SHORT, "", False),
    ("long-text", LONG, "", False),
    ("long-markdown", LONG_MD, "Kebijakan & Menu", True),
    ("unicode", UNICODE, "Uji Unicode", False),
)

PROFILES = ("faq", "legacy")


def _chunk_lock(text: str, title: str, is_markdown: bool, profile: str) -> dict:
    chunks = chunk_document(text, title=title, is_markdown=is_markdown, profile=profile)
    rows = []
    for chunk in chunks:
        body = chunk["body"]
        rows.append(
            {
                "chunk_index": chunk["chunk_index"],
                "heading": chunk["heading"],
                "length": len(body),
                "sha256": chunk["content_hash"],
                "token_count": chunk["token_count"],
                "prefix_sha256": hashlib.sha256(body[:64].encode("utf-8")).hexdigest(),
            }
        )
    # The whole-document digest makes a boundary shift visible even when the
    # per-chunk rows would be compared by eye.
    digest = hashlib.sha256(
        "\n".join(f"{row['chunk_index']}:{row['sha256']}" for row in rows).encode("utf-8")
    ).hexdigest()
    return {"chunks": rows, "count": len(rows), "digest": digest}


def collect() -> dict:
    lock = {}
    for name, text, title, is_markdown in FIXTURES:
        for profile in PROFILES:
            key = f"{name}/{profile}"
            lock[key] = _chunk_lock(text, title, is_markdown, profile)
    return lock


def main() -> int:
    print(json.dumps({"fixtures": collect()}, ensure_ascii=True, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
