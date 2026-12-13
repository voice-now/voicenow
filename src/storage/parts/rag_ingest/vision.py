"""NR-13: read PDF pages without text through a vision model.

Part of the :mod:`src.storage.rag_ingest` split; the facade re-exports every name here.
"""
from __future__ import annotations

import io
import os
import re
import sys


# ---------- NR-13: vision untuk halaman PDF tanpa teks ----------

_PAGE_MIN_CHARS = 80
_VISION_ALL_RATIO = 0.3
# Probe 6 Okt (halaman "Balinese Mini Desserts", DashScope intl, kunci LLM_*):
# qwen3-vl-plus 3,9 dtk & lengkap dgn harga per item; qwen-vl-max 5,9 dtk (+ label
# GF/vegan); qwen3-vl-flash 2,8 dtk tapi harga per item hilang.
_VISION_PROMPT = (
    "Transkripsikan SEMUA teks yang terlihat pada halaman ini apa adanya sebagai markdown. "
    "Judul/bagian sebagai '## <judul>'; setiap item sebagai '- <nama> — <deskripsi> — <harga>' bila ada. "
    "Salin nama, angka, dan harga persis; sertakan label seperti vegan/gluten-free/halal dan catatan pajak. "
    "Jangan menerjemahkan, meringkas, atau menambah apa pun yang tidak tertulis. Tanpa teks → balas kosong."
)


def _vision_call(png: bytes) -> str:
    """Satu halaman PNG → markdown via model vision OpenAI-compatible (vendor LLM_* yang sama)."""
    import base64

    import httpx

    from src.services.llm import _llm_vendor

    base, key, _ = _llm_vendor()
    r = httpx.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        timeout=60,
        json={
            "model": os.environ.get("RAG_VISION_MODEL", "qwen3-vl-plus"),
            "max_tokens": 1500,
            "temperature": 0,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
                {"type": "text", "text": _VISION_PROMPT},
            ]}],
        },
    )
    r.raise_for_status()
    return (r.json()["choices"][0]["message"].get("content") or "").strip()


_COVER_MAX_CHARS = 160


def _plain_lines(md: str) -> list[str]:
    out = []
    for ln in md.splitlines():
        t = " ".join(re.sub(r"[#*_>`]|^\s*-\s+", " ", ln).split())
        if t:
            out.append(t)
    return out


def _with_cover_context(pages_md: list[str]) -> list[str]:
    """NR-13: halaman SAMPUL (teks pendek, mis. "MAKE YOUR OWN BOWL") memberi
    konteks ke judul bagian halaman berikutnya sampai sampul baru.

    Sim 6 Okt: sampul "MAKE YOUR OWN BOWL — Check our separate menu!" berdiri
    sendiri; isinya (HOW TO ORDER, PICK YOUR RICE BASE) di halaman lain tanpa
    menyebut namanya → agen bilang "belum ada di catatan" / mengira Signature Bowls.
    Hanya baris PEMBEDA sampul yang dibawa (baris yang muncul di >1 sampul —
    nama bisnis, "Official partner of …" — dibuang).
    ponytail: heuristik panjang halaman; contextual retrieval LLM per chunk bila
    dokumen lain terbukti butuh konteks lintas halaman yang lebih kaya."""
    covers = [i for i, md in enumerate(pages_md) if len(" ".join(_plain_lines(md))) < _COVER_MAX_CHARS]
    freq: dict[str, int] = {}
    for i in covers:
        for ln in set(_plain_lines(pages_md[i])):
            freq[ln.casefold()] = freq.get(ln.casefold(), 0) + 1
    out: list[str] = []
    ctx = ""
    for i, md in enumerate(pages_md):
        if i in covers:
            distinct = [ln for ln in _plain_lines(md) if freq.get(ln.casefold(), 0) == 1]
            # Sampul halaman PERTAMA = sampul dokumen (tagline merek, mis. "BALINESE FOOD &
            # DESSERTS") — dibawa ke semua bagian membuat "dessert" mencocokkan minuman.
            # Hanya baris pembeda pertama (judul bagian) yang dibawa.
            ctx = distinct[0][:60] if (i > 0 and distinct and len(covers) > 1) else ""
            out.append(md)
            continue
        if ctx:
            md = re.sub(r"(?m)^(#{1,3})\s+(.+)$", lambda m: f"{m.group(1)} {ctx} — {m.group(2).strip()}", md)
        out.append(md)
    return out


def _vision_pages(data: bytes, pages: list[int]) -> dict[int, str]:
    """NR-13: {indeks halaman: markdown} untuk halaman tanpa teks. {} bila dimatikan
    (RAG_VISION=0), tanpa kunci, atau render gagal — pemanggil tetap punya teks pypdf
    dan cakupan dilaporkan jujur (pages_vision)."""
    import src.storage.rag_ingest as _facade  # late-bound: tests patch ``_get_api_key`` here

    if os.environ.get("RAG_VISION", "1").strip() == "0" or not _facade._get_api_key():
        return {}
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {}
    limit = int(os.environ.get("RAG_VISION_MAX_PAGES", "30") or 30)
    pngs: dict[int, bytes] = {}
    try:
        pdf = pdfium.PdfDocument(data)
        for i in pages[:limit]:  # PDFium tidak thread-safe → render berurutan (±0,4 dtk/halaman)
            buf = io.BytesIO()
            pdf[i].render(scale=1.5).to_pil().save(buf, format="PNG")
            pngs[i] = buf.getvalue()
    except Exception as e:
        print(f"[rag_ingest] render halaman PDF gagal: {e}", file=sys.stderr)
    out: dict[int, str] = {}

    def _one(i: int) -> tuple[int, str]:
        try:
            return i, _vision_call(pngs[i])
        except Exception as e:
            print(f"[rag_ingest] vision halaman {i + 1} gagal: {e}", file=sys.stderr)
            return i, ""

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, md in ex.map(_one, sorted(pngs)):
            if md:
                out[i] = md
    print(f"[rag_ingest] vision {len(out)}/{len(pages)} halaman tanpa teks terbaca", file=sys.stderr)
    return out
