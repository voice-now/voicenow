"""Ingest constants and shared helpers (hash, HTML strip, embed client).

Part of the :mod:`src.storage.rag_ingest` split; the facade re-exports every name here.
"""
from __future__ import annotations

import functools
import hashlib
import html as html_lib
import os
import re
import sys


# ---------- constants ----------
CHUNK_SIZE = 2000
CHUNK_OVERLAP = 256
# DashScope (OpenAI-compatible, LLM_BASE_URL) — terverifikasi 2026-09-22: 512 dims OK,
# maks 10 input per request (11 → 400 "batch size ... not larger than 10").
# Override provider embedding via env (6 Okt: Gemini OpenAI-compatible —
# EMBED_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai,
# EMBED_MODEL=gemini-embedding-001, dims 512 terverifikasi 200):
EMBED_BATCH = 10
# AIH-RAG-V3-20261115: v3@512 menggantikan v4@512 (BENCH3: ΔMRR hybrid +0,053/+0,077 di dua
# korpus, p_Holm 0,022). Model query WAJIB = model chunk: RPC hybrid_search_chunks menolak
# query_model yang berbeda dari rag_chunks.embedding_model (migrasi 20261115090000).
EMBED_MODEL = os.environ.get("EMBED_MODEL", "text-embedding-v3")
EMBED_DIMS = int(os.environ.get("EMBED_DIMS", "512"))
MAX_FILE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTS = {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}
BLOCKED_EXTS = {".exe", ".sh", ".bat", ".dll", ".so", ".dylib"}

# ---------- helpers ----------

def content_hash(body: str) -> str:
    return hashlib.sha256(body.strip().encode("utf-8")).hexdigest()


def _strip_html(html: str) -> str:
    # ponytail: regex strip, not BeautifulSoup dep
    html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<[^>]+>", " ", html)
    html = html_lib.unescape(html)  # &rsquo; &ccedil; &amp; → karakter asli (dulu tersimpan mentah)
    html = re.sub(r"\s+", " ", html)
    return html.strip()


def _token_count(text: str) -> int:
    try:
        import tiktoken  # type: ignore
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return len(text) // 4


def _get_api_key() -> str | None:
    return os.environ.get("LLM_API_KEY") or None


def embed_client(timeout: float = 60.0, max_retries: int = 2):
    """Klien embedding OpenAI-compatible. Prioritas env:
      1) EMBED_API_KEY (+ EMBED_BASE_URL/EMBED_MODEL/EMBED_DIMS) — provider
         embedding terpisah (6 Okt: Gemini gemini-embedding-001 @512 terverifikasi);
      2) cadangan: LLM_API_KEY + LLM_BASE_URL (DashScope, akun yang sama dgn LLM/STT).
    None bila tidak ada key atau paket openai tak ada.

    Dulu: OpenAI(api_key=LLM_API_KEY) TANPA base_url → key DashScope ditembakkan
    ke api.openai.com → 401 pasti → semua chunk ber-embedding NULL.
    """
    import src.storage.rag_ingest as _facade  # late-bound: tests patch ``_get_api_key`` here

    key = os.environ.get("EMBED_API_KEY") or _facade._get_api_key()
    if not key:
        return None
    base_url = os.environ.get("EMBED_BASE_URL") or os.environ.get("LLM_BASE_URL") or None
    return _cached_embed_client(key, base_url, timeout, max_retries)


@functools.lru_cache(maxsize=8)
def _cached_embed_client(key: str, base_url: str | None, timeout: float, max_retries: int):
    # NR-03: satu klien per (kunci, endpoint, timeout) — dulu klien OpenAI baru
    # per query = TLS handshake baru tiap giliran RAG (embed 1,37 dtk dingin).
    try:
        from openai import OpenAI  # type: ignore
    except ImportError as e:
        print(f"[rag_ingest] openai not installed: {e} — skip embed", file=sys.stderr)
        return None
    return OpenAI(api_key=key, base_url=base_url, timeout=timeout, max_retries=max_retries)
