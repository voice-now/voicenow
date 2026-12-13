"""ONB-R2: extraction-quality gate for URL/document uploads.

Part of the :mod:`src.storage.rag_ingest` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re


# ---------- ONB-R2: gerbang kualitas ekstraksi ----------

# Insiden 6 Okt: PDF "Menu" (URL) terekstrak sebagai stream biner mentah
# (/FlateDecode, base64, XMP) → 51 chunk sampah tersimpan, retrieval kembali
# sampah, agen mengarang jawaban. Ekstraksi yang gagal harus DITOLAK di pintu,
# bukan disimpan lalu diam-diam meracuni retrieval. Khusus URL non-HTML,
# extract_text_from_url mengembalikan r.text mentah (PDF utuh sebagai teks) —
# pola inilah yang paling sering menghasilkan chunk biner.

_BINARY_PDF_MARKERS = (
    "/FlateDecode", "/ASCII85Decode", "/LZWDecode", "/RunLengthDecode",
    "/CCITTFaxDecode", "/DCTDecode", "endobj", "startxref", "/Type/Page",
    "/MediaBox", "/Filter[", "/Length 1 0 R",
)


def _looks_like_binary_extract(text: str) -> bool:
    if any(m in text for m in _BINARY_PDF_MARKERS):
        return True
    tokens = text.split()
    if not tokens:
        return True
    # base64/XMP menghasilkan token raksasa; teks manusia praktis tanpa token >25 char.
    long_ratio = sum(1 for tk in tokens if len(tk) > 25) / len(tokens)
    return long_ratio > 0.10


def assess_extract_quality(text: str) -> dict:
    """Nilai kualitas hasil ekstraksi. ok=False → upload harus ditolak, jangan simpan.

    Paste (ketikan user) tidak lewat gerbang ini — selalu terbaca.
    """
    t = text or ""
    total = len(t)
    readable = sum(1 for ch in t if ch.isprintable() or ch.isspace())
    ratio = (readable / total) if total else 0.0
    words = len(re.findall(r"[^\W_]{2,}", t, re.UNICODE))
    binary_like = _looks_like_binary_extract(t)
    ok = total >= 20 and ratio >= 0.70 and words >= 10 and not binary_like
    return {
        "ok": ok,
        "chars": total,
        "readable_ratio": round(ratio, 3),
        "readable_words": words,
        "binary_like": binary_like,
    }
