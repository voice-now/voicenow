"""Strip vendor markup, markdown and unreadable symbols from spoken text.

Part of the :mod:`src.prompts.tts` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re


SOUND_TAGS = frozenset({"(laughs)", "(chuckle)", "(coughs)", "(clear-throat)", "(groans)", "(breath)", "(pant)", "(inhale)", "(exhale)", "(gasps)", "(sniffs)", "(sighs)", "(snorts)", "(burps)", "(lip-smacking)", "(humming)", "(hissing)", "(emm)", "(sneezes)"})


def sanitize_tts_markup(text: str, allow_tags: bool | None = None) -> str:
    if allow_tags is None:
        from src.prompts.tts import tts_markup_allowed  # late-bound: patched on the facade

        allow_tags = tts_markup_allowed()
    # NF-01 (docs/26 D4): simbol yang mengganggu pembacaan/transkrip — preseden
    # FIX-SLASH ("/" tak bersuara). Em/en dash → koma (jeda yang didengar);
    # ellipsis unicode → tiga titik ASCII (anchor insert_natural_pauses mencari
    # "..." ASCII); kutip keriting → lurus. Dijalankan SEBELUM konversi newline
    # agar dash di ujung baris ikut termakan \s*.
    text = text.replace("…", "...")
    text = re.sub(r"\s*[—–]\s*", ", ", text)
    for _curly, _plain in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'")):
        text = text.replace(_curly, _plain)
    # (0) FIX-TTS-MARKDOWN: LLM tetap mengeluarkan markdown meski templates.py:21
    # melarangnya (terbukti di log 2026-09-01 23:20: "- **Deluxe Villa**: ...").
    # Larangan di prompt tidak boleh jadi satu-satunya penjaga.
    # Urutan penting: bullet harus dibuang SELAGI newline masih ada, karena
    # anchor-nya awal baris. "Antar-jemput" aman — hyphen di tengah kata tidak
    # tersentuh.
    text = re.sub(r"\*\*|__|`", "", text)
    # NR-08: penekanan _kata_ & pemisah harga menu "// 18" (format PDF menu) —
    # dulu lolos ke TTS/bubble apa adanya.
    text = re.sub(r"(?<![\w])_([^_\n]+)_(?![\w])", r"\1", text)
    text = re.sub(r"\s+//\s*", ", ", text)  # butuh spasi sebelum — "https://" utuh
    text = re.sub(r"(?m)^[ \t]*[-*\u2022]\s+", "", text)
    text = re.sub(r"\s*\n\s*\n\s*", ". ", text)   # paragraf -> akhir kalimat
    text = re.sub(r"\s*\n\s*", ", ", text)          # ganti baris -> jeda
    # rapikan tanda baca yang menumpuk akibat dua substitusi di atas
    text = re.sub(r"(?<=[:;])\s*[,.]\s*", " ", text)  # "Kak:, Deluxe" -> "Kak: Deluxe"
    text = re.sub(r",\s*(?=[.;:!?])", "", text)
    text = re.sub(r"(,\s*){2,}", ", ", text)
    # NF-01 D4: sisa simbol terlarang — koma nyasar di awal baris/kalimat akibat
    # konversi dash, tilde, emoji, asterisk tunggal, heading markdown.
    text = re.sub(r"(?m)^\s*,\s*", "", text)
    text = text.replace("~", "")
    text = re.sub(
        "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2190-\u21FF\uFE0F\u200D]",
        "",
        text,
    )
    text = re.sub(r"(?<!\*)\*(?!\*)", "", text)
    text = re.sub(r"(?m)^#{1,6}\s+", "", text)
    # (a) sound tags: keep only if in SOUND_TAGS and allow_tags
    # SOUND_TAGS is source of truth, templates.py:20 mirrors it
    _tag_pat = re.compile(r" ?\([a-z][a-z-]{0,19}\)")

    def _tag_repl(m: re.Match[str]) -> str:
        raw = m.group(0)
        tag = raw.lstrip()
        if allow_tags and tag in SOUND_TAGS:
            return raw
        return ""

    text = _tag_pat.sub(_tag_repl, text)
    # (b) pause <#x#>: valid = \d{1,2}(\.\d{1,2})? 0.01-99.99 and allow_tags
    _pause_pat = re.compile(r"<#[^#]*#>")

    def _pause_repl(m: re.Match[str]) -> str:
        raw = m.group(0)
        inner = raw[2:-2]
        if allow_tags and re.fullmatch(r"\d{1,2}(?:\.\d{1,2})?", inner):
            try:
                v = float(inner)
                if 0.01 <= v <= 99.99:
                    return raw
            except Exception:
                pass
        return ""

    text = _pause_pat.sub(_pause_repl, text)
    # (c) consecutive pause markers separated by whitespace only -> keep first
    text = re.sub(r"(<#\d{1,2}(?:\.\d{1,2})?#>)(\s+<#\d{1,2}(?:\.\d{1,2})?#>)+", r"\1", text)
    # (d) collapse double spaces
    text = re.sub(r" {2,}", " ", text).strip()
    return text
