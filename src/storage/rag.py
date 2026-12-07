"""Gated hybrid retrieval — FTS5-first + pgvector RRF + token budget.

Ponytail: stdlib-first, reuse rag_ingest embed, no reranker/HyDE, 0 embed on fast-path.
"""
from __future__ import annotations

import logging
import os
import sys
from typing import Any

log = logging.getLogger(__name__)


def _get_supabase():
    from src.supabase_client import get_supabase_client

    return get_supabase_client()


def _estimate_tokens(text: str) -> int:
    try:
        import tiktoken  # type: ignore

        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return max(1, len(text) // 4)


# NR-03: cache embedding query in-proc — penelepon & LLM sering mengulang
# query yang sama ("menu dessert" 2x dalam 30 dtk di insiden 6 Okt).
# ponytail: dict FIFO 512 entri per proses; Redis bila multi-proses perlu berbagi.
_QUERY_EMB: dict[tuple, tuple[float, ...]] = {}
_QUERY_EMB_MAX = 512


def _embed_query(text: str, *, attempts: int = 1, timeout: float = 3.0, budget_s: float | None = None) -> list[float] | None:
    """Embed satu query via klien embedding bersama (rag_ingest.embed_client).
    None bila tanpa key atau gagal (caller memutuskan: voice fallback FTS, inbox handoff).

    NR-03: timeout 3 dtk tanpa retry — dulu default OpenAI 600 dtk + 2 retry,
    sehingga thread tool yang ditinggal timeout bisa hidup puluhan menit. Default
    (1 percobaan, 3 dtk) = jalur voice, tidak berubah. AIH-RAG-20261115: inbox
    meminta `attempts` > 1 dengan timeout per percobaan dalam total `budget_s`."""
    import time

    from src.storage.rag_ingest import EMBED_DIMS, EMBED_MODEL, embed_client

    client = embed_client(timeout=3.0, max_retries=0)
    if client is None:
        print("[rag] query_embed unavailable reason=no_client", file=sys.stderr)
        return None
    key = (EMBED_MODEL, EMBED_DIMS, " ".join((text or "").casefold().split()))
    hit = _QUERY_EMB.get(key)
    if hit is not None:
        return list(hit)
    budget = budget_s if budget_s is not None else timeout
    deadline = time.monotonic() + budget
    attempts = max(1, int(attempts))
    for attempt in range(1, attempts + 1):
        remaining = budget if attempt == 1 else deadline - time.monotonic()
        if attempt > 1 and remaining < 0.5:
            break
        t0 = time.monotonic()
        try:
            resp = client.embeddings.create(model=EMBED_MODEL, input=[text], dimensions=EMBED_DIMS,
                                            timeout=min(timeout, remaining))
            emb = list(resp.data[0].embedding)
        except Exception as e:
            # Hanya nama tipe: pesan provider bisa memuat isi permintaan.
            print(f"[rag] query_embed failed attempt={attempt}/{attempts} "
                  f"ms={(time.monotonic() - t0) * 1000:.0f} err={type(e).__name__}", file=sys.stderr)
            if attempt < attempts:
                time.sleep(max(0.0, min(0.25 * attempt, deadline - time.monotonic() - 0.5)))
            continue
        print(f"[rag] query_embed ok ms={(time.monotonic() - t0) * 1000:.0f} model={EMBED_MODEL} "
              f"dims={len(emb)} attempt={attempt}", file=sys.stderr)
        if len(_QUERY_EMB) >= _QUERY_EMB_MAX:
            _QUERY_EMB.pop(next(iter(_QUERY_EMB)))
        _QUERY_EMB[key] = tuple(emb)
        return emb
    return None


DUMMY_TENANT = "00000000-0000-0000-0000-000000000000"


def kb_is_local(tenant_id: str | None) -> bool:
    """Apakah knowledge.yaml / kb_search lokal proses ini MILIK tenant pemanggil?

    Ya untuk demo (tanpa tenant) dan container tenant (TENANT_ID env = tenant
    panggilan). Tidak untuk host yang melayani preview onboarding tenant lain —
    yaml host adalah KB demo Voice Now; memakainya = info bisnis bocor lintas
    tenant (terbukti 2026-09-22: "berapa biayanya" → harga Voice Now).
    """
    tid = (tenant_id or "").strip()
    return tid in ("", "unknown", DUMMY_TENANT) or tid == os.environ.get("TENANT_ID", "").strip()


def _get_ef_search() -> int:
    try:
        v = int(os.environ.get("RAG_EF_SEARCH", "40") or "40")
        return max(10, min(500, v))
    except Exception:
        return 40


def _set_guc(client: Any, tenant_id: str, ef_search: int) -> None:
    """Best-effort SET LOCAL for RLS + hnsw.ef_search. No-op if postgrest (expected)."""
    # supabase postgrest doesn't expose SET LOCAL; attempt rpc set_config if exists, else ignore
    # hybrid_search_chunks SECURITY INVOKER already filters via tenant_filter param, so RLS via GUC is defense-in-depth
    try:
        # Try via raw SQL if client has postgrest with rpc to set_config (not standard, ignore failure)
        pass
    except Exception:
        pass
    # For direct postgres (psycopg) path, we would do SET LOCAL here — kept for completeness
    # ponytail: no new dep, skip if not available
    _ = (client, tenant_id, ef_search)


# FTS kini OR antar-kata (migrasi 20260922000000): kata tanya/sambung Indonesia
# akan mencocokkan hampir semua chunk berbahasa Indonesia → saring sebelum RPC.
# ponytail: daftar pendek kata fungsi; perluas bila recall terbukti berisik.
_ID_STOPWORDS = frozenset(
    "apa apakah ada adakah berapa bagaimana gimana kapan dimana mana siapa kenapa mengapa "
    "yang di ke dari dan atau untuk dengan itu ini saja aja bisa boleh kah nya ya tidak "
    "saya kamu anda kami kita mau ingin tolong mohon".split()
)


def fts_query(q: str) -> str:
    """Buang kata fungsi Indonesia dari query FTS; kosong → pakai query asli."""
    kept = [w for w in q.split() if w.lower().strip("?!.,") not in _ID_STOPWORDS]
    return " ".join(kept) or q


def _log_search(mode: str, rows: list) -> None:
    """AIH-RAG-20261115: mode (hybrid = FTS+vektor, fts = tanpa embedding), jumlah baris, skor teratas.
    Tanpa teks query/chunk (audit: pertanyaan pelanggan bersifat privat)."""
    try:
        top = float(rows[0].get("score") or 0) if rows else 0.0
    except (TypeError, ValueError, AttributeError):
        top = 0.0
    print(f"[rag] search mode={mode} rows={len(rows)} top={top:.4f}", file=sys.stderr)


_OWN_MODEL = object()  # query_model default: EMBED_MODEL proses ini (yang meng-embed query)


def model_mismatch(e: BaseException) -> bool:
    """Error guard RPC (migrasi 20261115090000). Klien REST proyek melempar
    httpx.HTTPStatusError — pesan Postgres hanya ada di body respons, bukan str(e)."""
    body = getattr(getattr(e, "response", None), "text", "") or ""
    return "embedding_model_mismatch" in f"{e} {body}"


def hybrid_search_chunks(
    query_text: str,
    query_embedding: list[float] | None,
    tenant_id: str,
    match_count: int = 10,
    ef_search: int | None = None,
    *, strict: bool = False,
    query_model: Any = _OWN_MODEL,
    mode: str = "hybrid",
) -> list[dict]:
    """Hybrid RRF search. Supabase RPC first, FTS fallback if no client or RPC fails.

    Returns list of {id, document_id, tenant_id, chunk_index, body, title, score}
    sorted by score desc. tenant_filter is INSIDE both CTEs (DB side), never WHERE-after.
    ef_search: 40 default → 100 on low recall (caller handles recall check & retry).
    strict: distinguish a verified empty corpus from an unavailable/invalid
    retrieval. Inbox requires this; the voice fallback contract stays intact.
    query_model (AIH-RAG-V3-20261115): model yang meng-embed query_embedding; default
    EMBED_MODEL proses ini. None = tidak diketahui (container lama lewat bridge) →
    RPC tanpa guard, perilaku lama. Model chunk tenant berbeda → RPC menolak
    ('embedding_model_mismatch'): strict → error (inbox handoff), selain itu FTS saja —
    tidak pernah peringkat vektor lintas model.
    mode (AIH-RAG-HYBRID-20261115): "hybrid" (default, RRF FTS+vektor) atau "dense" —
    urutan vektor saja via RPC yang sama (query_text kosong → cabang FTS dilewati), tanpa
    migrasi. Dense tanpa vektor query = FTS seperti biasa; dense 0 baris (chunk tanpa
    embedding) → FTS. Voice (match_count 25) memakai dense: di korpus 152 chunk, chunk
    navigasi/boilerplate yang menang FTS mendorong jawaban dense dari #1 ke #7–24.
    """
    if mode not in ("hybrid", "dense"):
        raise ValueError(f"unknown RAG mode {mode!r}")
    q = (query_text or "").strip()
    if not q:
        return []
    match_count = max(1, min(30, int(match_count)))
    if ef_search is None:
        ef_search = _get_ef_search()
    if query_model is _OWN_MODEL:
        from src.storage import rag_ingest

        query_model = rag_ingest.EMBED_MODEL
    if not query_embedding:
        query_model = None
    dense = mode == "dense" and bool(query_embedding)

    # D-24: jembatan RAG ke container tenant (`tenant_bridge`) dihapus. Semua
    # pencarian dijalankan di host dengan RPC tenant-filtered di bawah.
    client = _get_supabase()
    if client is not None:
        # ponytail: GUC best-effort, no crash if postgrest doesn't support SET LOCAL
        _set_guc(client, tenant_id, ef_search)
        try:
            # RPC hybrid_search_chunks is SECURITY INVOKER with tenant_filter inside CTEs
            args = {
                "query_text": "" if dense else fts_query(q),
                "query_embedding": query_embedding,
                "tenant_filter": tenant_id,
                "match_count": match_count,
            }
            if query_model:  # tanpa kunci → RPC lama/baru sama-sama menerima (FTS & bridge lama)
                args["query_model"] = query_model
            rpc = client.rpc("hybrid_search_chunks", args).execute(timeout=4.0)  # NR-03: dulu default 15 dtk
            rows = rpc.data if strict else (rpc.data or [])
            # The RPC is expected to enforce tenant_filter in both search
            # branches. Do not trust a malformed or mismatched response with
            # service-role credentials: never pass another tenant's body on.
            if not isinstance(rows, list) or any(
                not isinstance(row, dict) or row.get("tenant_id") != tenant_id for row in rows
            ):
                log.error("RAG search returned an invalid tenant-bound response")
                if strict:
                    raise RuntimeError('invalid tenant RAG response')
                return []
            if dense and not rows:
                # ponytail: chunk ber-embedding NULL (ingest gagal embed, backfill manual) hanya
                # terjangkau FTS; tenant campuran sebagian NULL tetap kehilangannya sampai backfill.
                return hybrid_search_chunks(query_text, None, tenant_id, match_count, ef_search, strict=strict)
            # enrich with title via rag_documents lookup (batch)
            if rows:
                try:
                    doc_ids = list({r.get("document_id") for r in rows if r.get("document_id")})
                    if doc_ids:
                        dresp = (client.table("rag_documents").select("id, tenant_id, title")
                                 .eq("tenant_id", tenant_id).in_("id", doc_ids).execute(timeout=3.0))
                        tmap = {d["id"]: d.get("title") or "" for d in (dresp.data or [])
                                if isinstance(d, dict) and d.get("tenant_id") == tenant_id
                                and d.get("id") in doc_ids}
                        for r in rows:
                            r["title"] = tmap.get(r.get("document_id"), "")
                            # ensure score numeric
                            try:
                                r["score"] = float(r.get("score") or 0)
                            except Exception:
                                r["score"] = 0.0
                    else:
                        for r in rows:
                            r["title"] = ""
                except Exception:
                    for r in rows:
                        r.setdefault("title", "")
            _log_search("dense" if dense else "hybrid" if query_embedding else "fts", rows)
            return rows
        except Exception as e:
            if model_mismatch(e):
                print(f"[rag] model_mismatch query_model={query_model} "
                      f"action={'handoff' if strict else 'fts_only'}", file=sys.stderr)
                if strict:
                    raise RuntimeError('embedding model mismatch') from None
                return hybrid_search_chunks(query_text, None, tenant_id, match_count, ef_search)
            if strict:
                raise RuntimeError('tenant RAG retrieval unavailable') from None
            print(f"[rag] hybrid RPC failed, fallback FTS: {e}", file=sys.stderr)

    if strict:
        raise RuntimeError('tenant RAG authority unavailable')
    if not kb_is_local(tenant_id):
        return []
    # Fallback: local FTS via sqlite kb_search — hanya bila KB lokal milik tenant ini (kb_is_local)
    # Ponytail: reuse _raw_search_kb, map to hybrid shape with score=BM25 rank
    try:
        from src.storage.kb import _raw_search_kb  # type: ignore

        raw = _raw_search_kb(q, match_count * 3)
        # heuristic for paraphrase without vector: if 0 results, try keyword extraction
        if not raw:
            # extract meaningful tokens (>3 chars, not pronouns)
            import re as _re

            words = [w for w in _re.findall(r"\w+", q.lower()) if len(w) > 3 and w not in {"berapa", "itu", "tersebut", "ini", "yang", "untuk"}]
            # try each word until hit
            for w in words:
                raw = _raw_search_kb(w, match_count * 3)
                if raw:
                    break
            if not raw:
                raw = _raw_search_kb("harga", match_count * 3)
        out: list[dict] = []
        for i, r in enumerate(raw[:match_count]):
            out.append(
                {
                    "id": f"kb-{i}",
                    "document_id": None,
                    "tenant_id": tenant_id,
                    "chunk_index": i,
                    "body": r.get("body_text") or "",
                    "title": r.get("section") or "",
                    "pointer_line": r.get("pointer_line") or "",
                    "score": 1.0 / (1 + i),
                }
            )
        # Simple vector-less recall: if query_embedding provided but no DB, keep FTS only (no crash)
        _log_search("local_fts", out)
        return out
    except Exception as e:
        print(f"[rag] fallback FTS failed: {e}", file=sys.stderr)
        return []


# FASE-1.7: `kb_token_count` menembak Supabase SETIAP panggilan — terukur
# 195,7 ms p50 (194-216) — padahal ia hanya menggerbangi keputusan fast-path
# yang eksekusinya sendiri 0,2 ms. Itu ~650x biaya hal yang dijaganya, dibayar
# di setiap `search_business_info`. Jumlah token hanya berubah saat KB berubah.
#
# ponytail: cache TTL 300 dtk, bukan invalidasi eksplisit — edit KB terlihat
# dalam <=5 menit. Naikkan ke invalidasi dari jalur tulis KB (rag_ingest /
# PUT /api/knowledge) kalau KB basi terbukti jadi masalah nyata.
_KB_TOKEN_TTL_S = 300.0
_KB_TOKEN_CACHE: dict[str, tuple[float, int]] = {}


def _token_counts(tenant_id: str | None) -> tuple[int, int]:
    """(token knowledge.yaml, token rag_documents tenant) — di-cache per tenant
    selama _KB_TOKEN_TTL_S (lihat catatan di atas)."""
    import time as _time

    _key = tenant_id or ""
    _hit = _KB_TOKEN_CACHE.get(_key)
    if _hit is not None and (_time.monotonic() - _hit[0]) < _KB_TOKEN_TTL_S:
        return _hit[1]
    yaml_tokens = 0
    # P0-2: yaml host adalah KB demo Voice Now — bukan milik tenant preview
    # (insiden 2026-09-22). Hanya baca file bila KB lokal milik tenant ini.
    _local = tenant_id is None or kb_is_local(tenant_id)
    if _local:
        try:
            from pathlib import Path

            yp = Path("data/knowledge.yaml")
            if not yp.exists():
                yp = Path(__file__).resolve().parents[2] / "data" / "knowledge.yaml"
            if yp.exists():
                yaml_tokens = _estimate_tokens(yp.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            pass
    doc_tokens = 0
    if tenant_id:
        client = _get_supabase()
        if client is not None:
            try:
                resp = client.table("rag_documents").select("token_count").eq("tenant_id", tenant_id).execute()
                for row in (resp.data or []):
                    try:
                        doc_tokens += int(row.get("token_count") or 0)
                    except Exception:
                        pass
            except Exception:
                pass
    _KB_TOKEN_CACHE[_key] = (_time.monotonic(), (yaml_tokens, doc_tokens))
    return yaml_tokens, doc_tokens


def kb_token_count(tenant_id: str | None = None) -> int:
    """Sum token_count from rag_documents (supabase) + knowledge.yaml file.

    Fast, no embedding. Used for gated decision.
    """
    return sum(_token_counts(tenant_id))


def doc_token_count(tenant_id: str | None = None) -> int:
    """Token dokumen RAG tenant saja (0 = tenant belum mengunggah dokumen)."""
    return _token_counts(tenant_id)[1]
