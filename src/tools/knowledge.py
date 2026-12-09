"""Knowledge-base retrieval for ``search_business_info``.

Everything that touches the KB lives here: token counting, the per-tenant
lookup cache, the local FTS fast path, the dense/hybrid RPC path and the
token/char budgets that shape the evidence handed to the model.
"""
from __future__ import annotations

import logging
import os
import sys
from typing import NamedTuple

from src.tools.base import arg_int, env_int

_logger = logging.getLogger(__name__)


def _count_tokens(text: str) -> int:
    try:
        import tiktoken  # type: ignore

        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:
        return max(1, len(text) // 4)


# HUM-07 (§6.5) — cache lookup KB per tenant untuk `search_business_info`.
# Prospek 7 Okt: tiap pencarian membayar `kb_is_local` + `doc_token_count` +
# `kb_token_count`; `doc_token_count`/`kb_token_count` menembak Supabase
# (client init + query ±0,2 dtk PROSES PERTAMA, lalu 0 karena cache rag) dan
# `_embed_query` dingin ±0,8 dtk. Hasil lookup hanya berubah saat KB tenant
# berubah → TTL 5 menit (pola sama FASE-1.7 di rag `_token_counts`); lookup
# dijalankan sekali di awal panggilan lewat `warm_kb_lookup_cache()` sehingga
# pencarian pertama tidak lagi membayar cold-start.
_KB_LOOKUP_TTL_S = 300.0
_KB_LOOKUP_CACHE: dict[str, tuple[float, tuple[bool, int, int]]] = {}


def _kb_lookup_cached(tenant_id: str | None) -> tuple[bool, int, int]:
    """(kb_is_local, doc_tokens, kb_tokens) per tenant — cache TTL 300 dtk.

    Nilai mentah dari jalur lama (fallback baca knowledge.yaml bila
    `kb_token_count` gagal) dipertahankan apa adanya; yang ditambahkan hanya
    cache + satu titik pemanggilan.
    """
    import time as _time

    key = tenant_id or ""
    hit = _KB_LOOKUP_CACHE.get(key)
    if hit is not None and (_time.monotonic() - hit[0]) < _KB_LOOKUP_TTL_S:
        return hit[1]
    from src.storage.rag import doc_token_count, kb_is_local, kb_token_count

    local_kb = kb_is_local(tenant_id)
    doc_tokens = doc_token_count(tenant_id)
    token_count = 0
    try:
        token_count = kb_token_count(tenant_id)
    except Exception:
        if local_kb:
            try:
                from pathlib import Path as _P

                yp = _P("data/knowledge.yaml")
                if not yp.exists():
                    # parents[2] = repo root (this module lives in src/tools/).
                    yp = _P(__file__).resolve().parents[2] / "data" / "knowledge.yaml"
                if yp.exists():
                    token_count = _count_tokens(yp.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                token_count = 0
    value = (bool(local_kb), int(doc_tokens or 0), int(token_count or 0))
    _KB_LOOKUP_CACHE[key] = (_time.monotonic(), value)
    return value


def warm_kb_lookup_cache(tenant_id: str | None = None, *, warm_embed: bool = True) -> dict:
    """Panaskan lookup KB + klien embedding SEBELUM pencarian pertama.

    Best-effort (gagal = tidak fatal): `_kb_lookup_cached` mengisi cache TTL dan
    satu `_embed_query` pemanasan membuat TLS/klien DashScope siap sehingga
    kueri model pertama hanya membayar round-trip (±0,12 dtk terukur), bukan
    handshake (±0,8 dtk). Return ringkasan untuk log.
    """
    out: dict = {"lookup": None, "embed_ms": None, "error": None}
    try:
        out["lookup"] = _kb_lookup_cached(tenant_id)
    except Exception as e:
        out["error"] = str(e)
    if warm_embed:
        try:
            import time as _time

            from src.storage.rag import _embed_query

            t0 = _time.monotonic()
            _embed_query("jam buka layanan")
            out["embed_ms"] = round((_time.monotonic() - t0) * 1000, 1)
        except Exception as e:
            out["error"] = out["error"] or str(e)
    return out


def _apply_budget(rows: list[dict], budget: int, limit_k: int) -> tuple[list[dict], bool]:
    """Cap by token budget dropping lowest rank (last). rows sorted by score desc."""
    out: list[dict] = []
    total = 0
    for r in rows:
        body = r.get("body") or r.get("body_text") or r.get("snippet") or ""
        tok = _count_tokens(body)
        if total + tok > budget:
            remain = budget - total
            if remain > 20 and len(body) > 20:
                body = body[: remain * 4]
                r = dict(r)
                r["body"] = body
                r["_truncated"] = True
                out.append(r)
                total += remain
            break
        out.append(r)
        total += tok
        if len(out) >= limit_k:
            break
    truncated = total >= budget or len(out) < len(rows)
    return out, truncated


def _fast_path(q: str, top_k: int, max_chars: int, evidence_tokens: int) -> tuple[list[dict], bool, int]:
    from src.storage import _raw_search_kb

    raw = _raw_search_kb(q, top_k * 4)
    truncated = False
    capped: list[dict] = []
    total = 0
    total_tok = 0
    for r in raw:
        body = r.get("body_text") or ""
        tok = _count_tokens(body)
        if total + len(body) > max_chars or total_tok + tok > evidence_tokens:
            truncated = True
            remain_chars = max_chars - total
            remain_tok = evidence_tokens - total_tok
            if remain_chars > 0 and remain_tok > 20:
                body = body[: min(remain_chars, remain_tok * 4)]
            else:
                break
        capped.append({"section": r["section"], "pointer_line": r["pointer_line"], "snippet": body, "citation": {"title": r["section"], "chunk_index": 0, "document_id": None}})
        total += len(body)
        total_tok += _count_tokens(body)
        if len(capped) >= top_k:
            break
    return capped, truncated, len(raw)


# --- Dense / hybrid retrieval -------------------------------------------------


def _hybrid_search(q: str, rewritten_q: str, tenant_id: str, top_k: int, max_chars: int, evidence_tokens: int, ef_search_default: int, _rag_path_out: list | None = None) -> tuple[list[dict], bool, int, int, float]:
    import time as _time

    t0 = _time.monotonic()
    # JDG-C3: rag_path menandai sumber baris yang dikembalikan — "hybrid" bila
    # RPC Supabase sukses, "fts_fallback" bila jatuh ke FTS lokal. Ditulis ke
    # holder _rag_path_out (bukan return ke-6) agar mock/fake _hybrid_search
    # lama (5-tuple) di test lain tetap kompatibel. Driver transkrip
    # (scripts/jdg_text_eval.py, milik C2) membaca output["rag_path"].
    hybrid_rows, rag_path, ef = _retrieve_rows(q, rewritten_q, tenant_id, top_k, ef_search_default)
    capped_rows, truncated = _apply_budget(hybrid_rows, evidence_tokens, top_k)
    capped_rows, truncated = _cap_by_char_share(capped_rows, max_chars, truncated)
    retrieved = len(hybrid_rows)
    dt_ms = (_time.monotonic() - t0) * 1000
    if _rag_path_out is not None:
        _rag_path_out.append(rag_path)
    return _rows_to_results(capped_rows), truncated, retrieved, ef, dt_ms


def _retrieve_rows(
    q: str, rewritten_q: str, tenant_id: str, top_k: int, ef_search_default: int
) -> tuple[list[dict], str, int]:
    """Best-scored rows plus the path that produced them ("hybrid"/"fts_fallback")."""
    from src.storage import _raw_search_kb

    rag_path = "hybrid"
    query_emb = None
    try:
        from src.storage.rag import _embed_query

        query_emb = _embed_query(rewritten_q)
    except Exception:
        query_emb = None
    match_count = 25
    hybrid_rows: list[dict] = []
    ef = ef_search_default
    try:
        from src.storage.rag import hybrid_search_chunks

        # ponytail: retry "ef_search bump →100" dibuang — ef tak pernah sampai ke RPC
        # (_set_guc no-op), jadi panggilan kedua = hasil identik + ±200 ms per pencarian.
        # Kembalikan bila ef_search benar-benar dikirim ke pgvector.
        # AIH-RAG-HYBRID-20261115: voice = urutan dense. Hybrid@25 kalah dari dense di korpus
        # 152 chunk (MRR 0,678 vs 0,811, p<0,001): chunk boilerplate pemenang FTS melompati
        # jawaban dense. Inbox (top-4, default hybrid) tidak berubah. Rollback: hapus mode=.
        hybrid_rows = hybrid_search_chunks(rewritten_q, query_emb, tenant_id, match_count=match_count, ef_search=ef,
                                           mode="dense")
    except Exception as e:
        rag_path = "fts_fallback"
        _logger.warning("[rag] hybrid failed %s, fallback FTS", e)
    from src.storage.rag import kb_is_local

    # KB lokal (yaml) hanya cadangan bila milik tenant ini — di host itu KB demo Voice Now.
    if not hybrid_rows and kb_is_local(tenant_id):
        rag_path = "fts_fallback"
        raw = _raw_search_kb(q, top_k * 4)
        hybrid_rows = [{"body": r.get("body_text"), "title": r.get("section"), "chunk_index": 0, "document_id": None, "score": 1.0 / (1 + i)} for i, r in enumerate(raw)]
    return _sorted_by_score(hybrid_rows), rag_path, ef


def _sorted_by_score(rows: list[dict]) -> list[dict]:
    """Highest score first; unparsable scores keep their original order."""
    try:
        return sorted(rows, key=lambda x: float(x.get("score") or 0), reverse=True)
    except Exception:
        return rows


def _cap_by_char_share(rows: list[dict], max_chars: int, truncated: bool) -> tuple[list[dict], bool]:
    """Fair per-row character share so one long chunk cannot eat the budget.

    NR-10a: cap max_chars sungguhan — dulu hanya memotong baris terakhir bila
    kelebihan < panjangnya, jadi 5×2000 char lolos utuh (prompt turn2 7,4k token
    vs 2,2k tanpa sampah → TTFT & biaya naik). Isi per baris sampai total ≤ cap.
    NR-22: jatah adil per baris — satu chunk menu panjang (SIGNATURE BOWLS 1735 char)
    dulu menghabiskan anggaran sehingga "honey tempeh sama red rice" kehilangan chunk
    PICK YOUR RICE BASE (sim: "Red Rice belum ada di catatan"), dan sisa potongan
    3 char ("Men") ikut terkirim. ponytail: rata, bukan bobot skor — ubah bila top-1 sering terpotong.
    """
    share = max(350, max_chars // max(1, len(rows)))
    kept: list[dict] = []
    total = 0
    for r in rows:
        body = r.get("body") or ""
        room = min(max_chars - total, share)
        if room < 120:
            truncated = True
            break
        if len(body) > room:
            r = dict(r)
            r["body"] = body[:room]
            truncated = True
        kept.append(r)
        total += len(r.get("body") or "")
    return kept, truncated


def _rows_to_results(rows: list[dict]) -> list[dict]:
    """Model-facing result rows: section, snippet, citation and score."""
    results: list[dict] = []
    for r in rows:
        body = r.get("body") or ""
        title = r.get("title") or r.get("section") or ""
        citation = {"title": title, "chunk_index": r.get("chunk_index", 0), "document_id": r.get("document_id")}
        results.append({"section": title or r.get("section") or "RAG", "pointer_line": str(r.get("chunk_index", "")), "snippet": body, "citation": citation, "score": r.get("score")})
    return results


class _SearchParams(NamedTuple):
    """Search knobs after the argument + environment clamps."""

    top_k: int
    max_chars: int
    rag_threshold: int
    evidence_tokens: int
    ef_search: int


def _search_params(args: dict) -> _SearchParams:
    """Search knobs from args + env, clamped exactly as before."""
    # NR-22: skor RRF menu sangat datar (top-8 dalam 0,004) — chunk "PICK YOUR RICE BASE"
    # di peringkat 6 untuk "honey tempeh sama red rice" → minimal 8 baris, jatah char
    # dibagi rata di _hybrid_search (anggaran total tetap).
    top_k = max(8, min(10, arg_int(args.get("top_k"), 5)))
    # NR-10a: ±1,5 chunk (chunk 2000 char) — 1800 memotong chunk teratas (sim 6 Okt).
    max_chars = max(500, min(4000, arg_int(args.get("max_chars"), 3200)))
    return _SearchParams(
        top_k=top_k,
        max_chars=max_chars,
        rag_threshold=env_int("RAG_THRESHOLD_TOKENS", 10000),
        evidence_tokens=max(4000, min(6000, env_int("RAG_EVIDENCE_TOKENS", 5000))),
        ef_search=max(10, min(500, env_int("RAG_EF_SEARCH", 40))),
    )


def _search_tenant(args: dict) -> str:
    """Tenant for the lookup: explicit args, then the call context, then env."""
    tenant_id = args.get("__tenant_id__") or args.get("_tenant_id")
    if not tenant_id:
        try:
            from src.call_context import tenant_id_var as _tvar

            tenant_id = _tvar.get()
            if tenant_id in ("unknown", "", None):
                tenant_id = None
        except Exception:
            tenant_id = None
    tenant_id = tenant_id or os.environ.get("TENANT_ID") or "00000000-0000-0000-0000-000000000000"
    return str(tenant_id).strip() or "00000000-0000-0000-0000-000000000000"


def _has_referent(q: str) -> bool:
    """Pronoun/referent heuristic: such a query needs the documents, not the yaml."""
    pronouns = {"itu", "tersebut", "ini"}
    q_lower_words = set(q.lower().split())
    return bool(q_lower_words & pronouns) or any(p in q.lower() for p in pronouns)


def _uses_fast_path(
    params: _SearchParams, local_kb: bool, doc_tokens: int, token_count: int, q: str, has_pronoun: bool
) -> bool:
    """Local yaml FTS answers only a small local KB (FASE-1.3 threshold of 6 words)."""
    # FASE-1.3: ambang kata dinaikkan 3 → 6 supaya cocok dengan kontrak yang
    # ditulis prompt sendiri ke model ("Param query 2-6 kata Bahasa Indonesia",
    # section TOOL). Dengan ambang 3, query khas LLM (5-6 kata) SELALU jatuh ke
    # hybrid: round-trip Supabase 180-300 ms (dipanggil dua kali saat recall
    # rendah) yang pada KB demo mengembalikan 0 baris, lalu tetap fallback ke
    # FTS lokal yang menjawab dalam ~1 ms.
    if params.rag_threshold == 0:
        return False
    return (
        bool(local_kb)
        and not doc_tokens
        and token_count < params.rag_threshold
        and len(q.split()) <= 6
        and not has_pronoun
    )


def _fast_path_payload(q: str, params: _SearchParams, tenant_id: str, token_count: int) -> dict:
    capped, truncated, retrieved = _fast_path(q, params.top_k, params.max_chars, params.evidence_tokens)
    _logger.info("[rag] fast-path token_count=%s q_len=%d retrieved=%s used=%s budget=%s", token_count, len(q), retrieved, len(capped), params.evidence_tokens)
    print(f"[rag] fast-path tenant={str(tenant_id)[:8]} q_len={len(q)} token_count={token_count} retrieved={retrieved} used={len(capped)}", file=sys.stderr)
    return {"ok": True, "results": capped, "truncated": truncated, "rag_path": "fts_fallback"}


def _hybrid_payload(q: str, params: _SearchParams, tenant_id: str, token_count: int) -> dict:
    _path_holder: list = []
    try:
        results, truncated, retrieved, ef, dt_ms = _hybrid_search(q, q, tenant_id, params.top_k, params.max_chars, params.evidence_tokens, params.ef_search, _path_holder)
    except TypeError:
        # Fake _hybrid_search lama di test (tanpa param holder) — fallback
        # tanpa penanda; rag_path default "hybrid".
        results, truncated, retrieved, ef, dt_ms = _hybrid_search(q, q, tenant_id, params.top_k, params.max_chars, params.evidence_tokens, params.ef_search)
    rag_path = _path_holder[0] if _path_holder else "hybrid"
    _logger.info("[rag] hybrid token_count=%s q_len=%d ef=%s retrieved=%s used=%s dt_ms=%.1f budget=%s truncated=%s", token_count, len(q), ef, retrieved, len(results), dt_ms, params.evidence_tokens, truncated)
    print(f"[rag] hybrid tenant={str(tenant_id)[:8]} q_len={len(q)} token_count={token_count} ef={ef} retrieved={retrieved} used={len(results)} dt_ms={dt_ms:.1f} mode=dense", file=sys.stderr)
    return {"ok": True, "results": results, "truncated": truncated, "rag_path": rag_path}


# --- search_business_info -----------------------------------------------------


def _search_business_info(args: dict) -> dict:
    """Search the tenant knowledge base (no commercial funnel in the core)."""
    return _search_business_info_kb(args)


def _search_business_info_kb(args: dict) -> dict:
    from src.storage import init_db

    init_db()
    q = (args.get("query") or "").strip()
    if not q:
        return {"ok": True, "results": [], "truncated": False}
    params = _search_params(args)
    tenant_id = _search_tenant(args)
    # Dokumen tenant dulu: fast-path (FTS yaml lokal) hanya untuk KB lokal milik
    # tenant ini yang belum punya dokumen. Host yang melayani preview tenant lain
    # tak boleh menjawab dari yaml-nya (KB demo Voice Now).
    # HUM-07: satu lookup ter-cache (TTL 300 dtk) menggantikan tiga panggilan
    # langsung per pencarian.
    local_kb, doc_tokens, token_count = _kb_lookup_cached(tenant_id)
    if not local_kb and not doc_tokens:
        # ONB-R1 observability: jalur senyap ini tak terlihat di journald (log
        # INFO src.tools tidak sampai), padahal inilah tanda tenant tanpa KB —
        # bukti retrieval yang dibutuhkan saat verifikasi funnel.
        print(f"[rag] empty tenant={str(tenant_id)[:8]} q_len={len(q)} (tenant tanpa dokumen KB & bukan KB lokal)", file=sys.stderr)
        return {"ok": True, "results": [], "truncated": False}
    has_pronoun = _has_referent(q)
    if has_pronoun:
        _logger.info("[rag] heuristic pronoun detected q_len=%d", len(q))
    if _uses_fast_path(params, local_kb, doc_tokens, token_count, q, has_pronoun):
        return _fast_path_payload(q, params, tenant_id, token_count)
    return _hybrid_payload(q, params, tenant_id, token_count)
