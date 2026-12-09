"""``chunk_document`` / ``chunk_sections``: FAQ-aware and legacy chunking.

Part of ``src/storage/rag_ingest.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import os
import re
import unicodedata

from src.storage.rag_ingest import (  # shared namespace: bound before this part
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    content_hash,
)


# ---------- chunk_document ----------

def _split_markdown_sections(text: str) -> list[tuple[str, str]]:
    """Return list of (heading_path, body). Try MarkdownHeaderTextSplitter, fallback regex."""
    try:
        from langchain_text_splitters import MarkdownHeaderTextSplitter  # type: ignore
        splitter = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")])
        docs = splitter.split_text(text)
        out = []
        for d in docs:
            # d.metadata contains h1/h2/h3
            meta = getattr(d, "metadata", {}) or {}
            heading = " > ".join(str(meta[k]) for k in ("h1", "h2", "h3") if meta.get(k))
            out.append((heading, d.page_content))
        if out:
            return out
    except Exception:
        pass
    # fallback: split by heading regex
    pattern = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)
    parts: list[tuple[str, str]] = []
    last_heading = ""
    last_pos = 0
    for m in pattern.finditer(text):
        start = m.start()
        # chunk before heading
        body = text[last_pos:start].strip()
        if body:
            parts.append((last_heading, body))
        last_heading = m.group(2).strip()
        last_pos = m.end()
    tail = text[last_pos:].strip()
    if tail:
        parts.append((last_heading, tail))
    if not parts:
        return [("", text)]
    return parts


# ---------- AIH-RAG-20261115: profil chunk FAQ/topic-aware ----------
# Satu jendela 2000 char mencampur 4–6 topik FAQ → embedding kabur dan inbox
# (potong 700 char per blok) sering kehilangan jawabannya. Profil "faq": unit =
# pertanyaan + jawabannya (atau paragraf prosa), dikemas 400–900 char tanpa
# memotong kalimat, prefix "judul — bagian [bahasa]". Dokumen tanpa FAQ tetap
# dipotong per kalimat (fallback prosa) dengan overlap satu kalimat pendek.
FAQ_MIN_CHARS = 400
FAQ_MAX_CHARS = 900
FAQ_OVERLAP_CHARS = 150
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=\S)")
_ABBREV_END = re.compile(r"(?i)(?:^|\s)(?:jl|jln|no|kab|kec|kel|dr|mr|mrs|ms|st|rp|dll|dsb|tel|telp|hp|wa|vs|etc|e\.g|i\.e)\.$")
_Q_LABEL = re.compile(r"(?i)^(?:q|t|tanya|pertanyaan|question)\s*[:.]")
_A_LABEL = re.compile(r"(?i)^(?:a|j|jawab|jawaban|answer)\s*[:.]")
_LANG_WORDS = {
    "id": frozenset("yang dan di ke dari untuk dengan ini itu ada tidak kami anda kamu bisa apa apakah berapa "
                    "jam buka tutup harga dan atau juga sudah belum kalau saja akan dapat setiap hari".split()),
    "en": frozenset("the and to of for with is are you we our your can do does have has what when where how "
                    "open close price yes not this that from will be".split()),
}


def _chunk_lang(text: str) -> str:
    """Bahasa kasar per chunk (prefix embedding); ponytail: hitung kata fungsi, bukan detektor."""
    words = re.findall(r"[^\W\d_]+", text.casefold())
    ids = sum(w in _LANG_WORDS["id"] for w in words)
    ens = sum(w in _LANG_WORDS["en"] for w in words)
    if ids >= 2 * max(ens, 1):
        return "id"
    if ens >= 2 * max(ids, 1):
        return "en"
    return "id+en" if ids and ens else ""


def _pieces(body: str) -> list[tuple[str, bool]]:
    """Kalimat (teks, awal_baris). Tidak memecah setelah singkatan (Jl., No., Rp.)."""
    out: list[tuple[str, bool]] = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        first = True
        for s in _SENT_SPLIT.split(line):
            if out and not first and _ABBREV_END.search(out[-1][0]):
                out[-1] = (out[-1][0] + " " + s, out[-1][1])
                continue
            out.append((s, first))
            first = False
    return out


def _join(pieces: list[tuple[str, bool]]) -> str:
    return "".join(("\n" if nl else " ") + s if i else s for i, (s, nl) in enumerate(pieces))


def _units(body: str) -> list[tuple[bool, list[tuple[str, bool]]]]:
    """(is_faq, kalimat): deret pertanyaan + jawaban sesudahnya = satu unit FAQ;
    kalimat sebelum pertanyaan pertama = unit prosa."""
    units: list[list] = []  # [is_faq, has_answer, pieces]
    for s, nl in _pieces(body):
        is_q = s.endswith("?") or bool(_Q_LABEL.match(s))
        if is_q and not _A_LABEL.match(s):
            if units and units[-1][0] and not units[-1][1]:
                units[-1][2].append((s, nl))
            else:
                units.append([True, False, [(s, nl)]])
        elif units:
            units[-1][2].append((s, nl))
            units[-1][1] = True
        else:
            units.append([False, True, [(s, nl)]])
    return [(u[0], u[2]) for u in units]


def _hard_split(s: str, nl: bool) -> list[tuple[str, bool]]:
    """Kalimat > FAQ_MAX_CHARS (teks HTML tanpa tanda baca) → potong di spasi."""
    out = []
    while len(s) > FAQ_MAX_CHARS:
        cut = s.rfind(" ", 0, FAQ_MAX_CHARS)
        cut = cut if cut > FAQ_MAX_CHARS // 2 else FAQ_MAX_CHARS
        out.append((s[:cut].strip(), nl))
        s, nl = s[cut:].strip(), False
    return out + ([(s, nl)] if s else [])


def _pack(units: list[tuple[bool, list[tuple[str, bool]]]]) -> list[tuple[bool, list[tuple[str, bool]]]]:
    """Kemas unit utuh ≤ FAQ_MAX_CHARS; unit lebih panjang dipotong per kalimat
    dengan overlap satu kalimat pendek; chunk < FAQ_MIN_CHARS digabung tetangga bila muat."""
    chunks: list[list] = []  # [is_faq, pieces]
    cur: list = [False, []]
    for is_faq, pieces in units:
        if len(_join(pieces)) > FAQ_MAX_CHARS:
            if cur[1]:
                chunks.append(cur)
                cur = [False, []]
            part: list[tuple[str, bool]] = []
            for s, nl in (p for s0, nl0 in pieces for p in _hard_split(s0, nl0)):
                if part and len(_join(part + [(s, nl)])) > FAQ_MAX_CHARS:
                    chunks.append([is_faq, part])
                    tail = part[-1]
                    part = [tail] if len(tail[0]) <= FAQ_OVERLAP_CHARS and len(tail[0]) + len(s) < FAQ_MAX_CHARS else []
                part.append((s, nl))
            if part:
                chunks.append([is_faq, part])
            continue
        if cur[1] and len(_join(cur[1] + pieces)) > FAQ_MAX_CHARS:
            chunks.append(cur)
            cur = [False, []]
        cur = [cur[0] or is_faq, cur[1] + pieces]
    if cur[1]:
        chunks.append(cur)
    merged: list[list] = []
    for c in chunks:
        if merged and (len(_join(c[1])) < FAQ_MIN_CHARS or len(_join(merged[-1][1])) < FAQ_MIN_CHARS) \
                and len(_join(merged[-1][1] + c[1])) <= FAQ_MAX_CHARS:
            merged[-1] = [merged[-1][0] or c[0], merged[-1][1] + c[1]]
        else:
            merged.append(c)
    return [(c[0], c[1]) for c in merged]


def _chunk_faq(sections: list[tuple[str, str]], title: str) -> list[tuple[str, str]]:
    """(heading, body berprefix) per chunk profil faq."""
    out = []
    for heading, body in sections:
        for is_faq, pieces in _pack(_units(body)):
            raw = _join(pieces).strip()
            if not raw:
                continue
            section = heading or ("FAQ" if is_faq else "")
            lang = _chunk_lang(raw)
            prefix = " — ".join(p for p in (title, section) if p) + (f" [{lang}]" if lang else "")
            out.append((heading, (prefix.strip() + "\n\n" + raw) if prefix.strip() else raw))
    return out


def chunk_document(text: str, title: str = "", is_markdown: bool = False, profile: str | None = None) -> list[dict]:
    """Chunk text with heading prefix. profile (default env RAG_CHUNK_PROFILE, else "faq"):
    "faq" = FAQ/topic-aware 400–900 char (AIH-RAG-20261115, dipilih lewat benchmark
    runs/AIH-RAG-20261115); "legacy" = jendela 2000 char overlap 256 (rollback).

    Returns list of {body, chunk_index, heading, token_count, content_hash}
    Note: token_count via tiktoken if available else len//4 (never mix per ingest).
    """
    profile = (profile or os.environ.get("RAG_CHUNK_PROFILE") or "faq").strip().lower()
    if profile not in ("legacy", "faq"):
        raise ValueError(f"unknown RAG_CHUNK_PROFILE: {profile}")
    # NFKC: ligatur PDF ("ﬁ", "ﬂ") → "fi"/"fl" supaya FTS & embedding cocok dengan ketikan biasa
    text = unicodedata.normalize("NFKC", text or "").strip()
    if not text:
        return []
    # markdown-aware split into sections
    return chunk_sections(_split_markdown_sections(text) if is_markdown else [("", text)], title, profile)


def chunk_sections(sections: list[tuple[str, str]], title: str = "", profile: str = "faq") -> list[dict]:
    """Chunk (heading, body) yang sudah dipisah; dipakai juga re-index (scripts/rag_reindex.py)."""
    # choose token estimator once per ingest (no mix)
    try:
        _has_tiktoken = True
    except Exception:
        _has_tiktoken = False

    def tok_len(s: str) -> int:
        if _has_tiktoken:
            try:
                import tiktoken  # type: ignore
                return len(tiktoken.get_encoding("cl100k_base").encode(s))
            except Exception:
                return len(s) // 4
        return len(s) // 4

    if profile == "faq":
        return [{"body": b, "chunk_index": i, "heading": h, "token_count": tok_len(b), "content_hash": content_hash(b)}
                for i, (h, b) in enumerate(_chunk_faq(sections, title))]

    chunks: list[dict] = []
    idx = 0
    for heading, body in sections:
        body = body.strip()
        if not body:
            continue
        # sliding window over body
        start = 0
        n = len(body)
        while start < n:
            raw = body[start:start + CHUNK_SIZE]
            if not raw.strip():
                start += CHUNK_SIZE - CHUNK_OVERLAP
                continue
            # prepend title + heading_path
            prefix_parts = []
            if title:
                prefix_parts.append(title)
            if heading:
                prefix_parts.append(heading)
            prefix = " — ".join(prefix_parts) + "\n\n" if prefix_parts else ""
            chunk_body = (prefix + raw).strip()
            # ensure not exceeding wildly due to prefix; if needed truncate raw
            # (prefix at most ~200 chars, negligible)
            chunks.append({
                "body": chunk_body,
                "chunk_index": idx,
                "heading": heading,
                "token_count": tok_len(chunk_body),
                "content_hash": content_hash(chunk_body),
            })
            idx += 1
            if start + CHUNK_SIZE >= n:
                break
            start += CHUNK_SIZE - CHUNK_OVERLAP

    return chunks
