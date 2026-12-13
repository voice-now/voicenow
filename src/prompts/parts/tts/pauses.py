"""Deterministic pause markup before the important part of a sentence.

Part of the :mod:`src.prompts.tts` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re


# NF-01 D3: marker "info penting" untuk anchor pause — kata, bukan digit,
# karena normalize_for_tts sudah mengubah digit jadi kata sebelum fungsi ini.
_PAUSE_INFO_RE = re.compile(
    r"\b(rupiah|ribu|juta|miliar|triliun|persen|menit|jam|tanggal|gratis"
    r"|thousand|million|billion|trillion|percent|minutes?|free)\b",
    re.IGNORECASE,
)


def insert_natural_pauses(
    text: str, lang: str = "id", allow_markup: bool | None = None
) -> str:
    """Sisipkan SATU pause markup deterministik sebelum info penting.

    NF-01 (docs/26 D3): anchor pertama = koma TERAKHIR yang menuntun segmen
    berisi info penting (harga/waktu/jumlah — marker kata, karena normalizer
    sudah mengubah digit jadi kata sebelum fungsi ini dipanggil). Tanpa koma
    ber-marker → perilaku lama: koma terakhir, atau ellipsis "..." bila
    posisinya lebih belakang (nilai pause 0.5). Nilai pause marker: <#0.3#>.
    Tidak menyisipkan bila teks sudah mengandung "<#", bila anchor berada di
    ujung tanpa teks penting di belakangnya, atau bila markup tidak
    diizinkan (allow_markup eksplisit untuk test offline; bila None memakai
    tts_markup_allowed()). Deterministik, tanpa jaringan; sanitizer tetap
    penguasa akhir saat wiring (VP-05) memanggilnya. Parameter lang disimpan
    demi API wiring — perilaku kedua bahasa sama.
    """
    if allow_markup is None:
        from src.prompts.tts import tts_markup_allowed  # late-bound: patched on the facade

        allow_markup = tts_markup_allowed()
    if not allow_markup or "<#" in text:
        return text
    anchor_end: int | None = None
    pause = "<#0.3#>"
    for idx in reversed([m.start() for m in re.finditer(",", text)]):
        if _PAUSE_INFO_RE.search(text[idx + 1:]):
            anchor_end = idx + 1
            break
    if anchor_end is None:
        comma_idx = text.rfind(",")
        ell_idx = text.rfind("...")
        if comma_idx < 0 and ell_idx < 0:
            return text
        if ell_idx > comma_idx:  # termasuk kasus tak ada koma (-1 < ell_idx)
            anchor_end, pause = ell_idx + 3, "<#0.5#>"
        else:
            anchor_end = comma_idx + 1
    tail = text[anchor_end:]
    if not tail.strip(" .!?…"):
        return text  # anchor di ujung — tidak ada "info penting" di belakangnya
    return f"{text[:anchor_end]} {pause} {tail.lstrip()}"
