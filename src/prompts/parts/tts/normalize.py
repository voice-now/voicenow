"""``normalize_for_tts`` and the ``tts_markup_allowed`` policy switch.

Part of the :mod:`src.prompts.tts` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re

from src.prompts.parts.tts.numbers import (
    _RP_RE,
    _SPACE_TH_RP_RE,
    _SPACE_TH_UNIT_RE,
    _en_int_to_words,
    _int_to_words,
    _rupiah_with_magnitude,
    _rupiah_with_magnitude_en,
)
from src.prompts.parts.tts.time import (
    _BULAN_ID,
    _TANGGAL_SLASH_RE,
    _TIME_RE,
    _time_to_words,
)


def normalize_for_tts(text: str, lang: str = "id") -> str:
    # lang="id" = perilaku lama IDENTIK (patokan: seluruh selftest lama harus
    # tetap hijau, nol regresi). lang="en": JANGAN konversi angka/jam ke kata
    # Indonesia (F9 — angka dibiarkan digit, MiniMax + language_boost "English"
    # yang membacanya, F3); yang tetap diucapkan hanya pola Rp/IDR, dan itu
    # dalam kata INGGRIS. Telepon tetap digit-per-digit di kedua bahasa.
    is_en = lang == "en"
    # 0a) VP-03 ribuan ber-spasi — DIEKSEKUSI SEBELUM rule lama yang relevan:
    #     "Rp 2 000" -> "Rp 2000" (lalu jalur rule Rp), "2 000 rupiah" ->
    #     "2.000 rupiah" (lalu jalur rule ribuan-titik). Syarat semua grup
    #     tepat 3 digit agar "2 3" tidak tersentuh.
    text = _SPACE_TH_RP_RE.sub(lambda m: m.group(1) + m.group(2).replace(" ", ""), text)
    text = _SPACE_TH_UNIT_RE.sub(lambda m: m.group(1).replace(" ", "."), text)
    # 0b) VP-03 tanggal slash gaya ID setelah kata "tanggal" — sebelum rule
    #     digit agar tidak menjadi "lima belas/satu/2026" (F9). Hari & bulan
    #     harus valid (1-31 / 1-12); di luar itu dibiarkan apa adanya.
    if not is_en:
        def _tanggal_repl(m: "re.Match[str]") -> str:
            d, mo, yr = int(m.group(2)), int(m.group(3)), m.group(5)
            if not (1 <= d <= 31 and 1 <= mo <= 12):
                return m.group(0)
            out = f"{m.group(1)}{d} {_BULAN_ID[mo]}"
            return f"{out} {yr}" if yr else out

        text = _TANGGAL_SLASH_RE.sub(_tanggal_repl, text)
    # 1) Harga berprefix Rp/IDR — termasuk "Rp1.500.000", "Rp 1.500.000,00",
    #    "Rp 1,5 juta". Group wajib berakhir digit agar koma klausa
    #    ("…1.500.000, termasuk sarapan") tidak ikut termakan.
    # FIX-TTS-RUPIAH: tangkap kata satuan yang menyusul ("Rp 350 ribu"). Tanpa ini
    # rupiah_to_words menempel " rupiah" di tengah frasa -> "tiga ratus lima puluh
    # rupiah ribu" (terdengar di panggilan 2026-09-01 23:20).
    _repl = _rupiah_with_magnitude_en if is_en else _rupiah_with_magnitude
    text = _RP_RE.sub(_repl, text)
    if is_en:
        # NF-03 (docs/26 D6): magnitude TANPA prefix Rp di kalimat EN —
        # "200 ribu"/"2 juta" (digit + kata satuan Indonesia) dikonversi ke kata
        # Inggris; digit tanpa satuan dibiarkan untuk MiniMax+boost English (F3).
        def _en_mag(m: "re.Match[str]") -> str:
            raw = m.group(1).replace(",", ".")  # desimal koma gaya ID "1,5"
            factor = {
                "ribu": 1_000, "juta": 1_000_000,
                "miliar": 1_000_000_000, "triliun": 1_000_000_000_000,
            }[m.group(2)]
            return _en_int_to_words(int(float(raw) * factor))

        text = re.sub(
            r"\b(\d+(?:[.,]\d+)?)\s*(ribu|juta|miliar|triliun)\b",
            _en_mag,
            text,
        )
    if not is_en:
        # 2) Angka ber-separator ribuan TANPA prefix ("harga Deluxe 1.500.000") —
        #    MiniMax membaca mentah jadi ambigu ("satu rupiah,5"). ' rupiah'
        #    di-append hanya bila belum ada; kalau sudah mengikuti, re-emit apa adanya.
        text = re.sub(
            r"\b(\d{1,3}(?:\.\d{3})+)\b(\s?rupiah)?",
            lambda m: _int_to_words(int(m.group(1).replace(".", ""))) + (m.group(2) or " rupiah"),
            text,
        )
        # 2b) Jam ("14.00", "14:30") — WAJIB sebelum rule digit di bawah.
        #     Ditaruh setelah rule ribuan: pemisah ribuan butuh 3 digit, jam butuh 2,
        #     jadi keduanya tidak bisa saling memakan.
        text = _TIME_RE.sub(_time_to_words, text)
        # 3) Digit berdiri sendiri 0-99 ("2 orang", "untuk 4", "tanggal 15") —
        #    MiniMax sering membacanya Latin ("two"/"four"). Nomor telepon aman:
        #    "081234567890" tak punya word-boundary internal sehingga tak tersentuh
        #    di sini; aturan spasi-telepon jalan SETELAH rule ini.
        text = re.sub(r"\b(\d{1,2})\b", lambda m: _int_to_words(int(m.group(1))), text)
    # 4) Slash harga-per-satuan ("/malam", "/orang") → " per " — MiniMax
    #    melewatkan "/" tanpa suara. Hanya unit whitelist agar "dan/atau"
    #    tidak salah jadi "dan per atau". Tetap berlaku di lang="en" (teks EN
    #    memakai "per night" dari LLM — unit Inggris tidak ada di whitelist
    #    dan tidak diterjemahkan, sesuai spesifikasi VP-03).
    text = re.sub(
        r"\s*/\s*(malam|orang|pax|kamar|unit|tamu|jam|hari|bulan|minggu|sesi)\b",
        r" per \1",
        text,
    )
    text = re.sub(r"\b0\d{8,12}\b", lambda m: " ".join(m.group()), text)
    return text

def tts_markup_allowed() -> bool:
    """Omni handles delivery natively; text must not contain vendor markup."""
    return False
