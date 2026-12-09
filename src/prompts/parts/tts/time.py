"""Clock, date and opening-hours → spoken Indonesian.

Part of ``src/prompts/tts.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import re

from src.prompts.tts import _int_to_words  # shared namespace: bound before this part


# FIX-TTS-JAM: 24-jam -> sebutan lisan Indonesia. Tanpa aturan ini rule digit
# di bawah memecah "14.00" jadi "empat belas" + "nol" dan meninggalkan titiknya,
# yang dibaca MiniMax sebagai akhir kalimat (+51% durasi, terukur 7,21s vs 4,77s).
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3])[.:]([0-5]\d)\b")

# VP-03 (F9): tanggal slash gaya ID yang diawali kata "tanggal"
# ("tanggal 15/01/2026" -> "tanggal 15 Januari 2026", nama bulan Indonesia
# penuh). Hanya mode id — format US beda, jangan tebak.
_TANGGAL_SLASH_RE = re.compile(r"\b(tanggal\s+)(\d{1,2})/(\d{1,2})(/(\d{4}))?\b")
_BULAN_ID = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
             "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


def _periode(h24: int) -> str:
    if 4 <= h24 <= 10:
        return "pagi"
    if 11 <= h24 <= 14:
        return "siang"
    if 15 <= h24 <= 17:
        return "sore"
    return "malam"


def _time_to_words(m: "re.Match[str]") -> str:
    h24, mm = int(m.group(1)), int(m.group(2))
    h12 = h24 % 12 or 12
    out = f"{_int_to_words(h12)} {_periode(h24)}"
    if mm:
        out += f" lewat {_int_to_words(mm)}"
    return out

# WA-TIME (3 Nov): jam → kata alami untuk teks yang masuk model S2S. Omni
# menyalin digit "10.00 – 22.00" apa adanya lalu membacanya "sepuluh nol" /
# "dua dua nol" (laporan handset 3 Nov 01.18 WITA). spell_rupiah sengaja tidak
# menyentuh jam — konversi jam dilakukan di sini dan dipakai INFO INTI.
_HOURS_RANGE_RE = re.compile(
    r"\b([01]?\d|2[0-3])[.:]([0-5]\d)\s*[–—-]\s*([01]?\d|2[0-3])[.:]([0-5]\d)\b"
)
_HOURS24_RE = re.compile(r"\b24\s*jam\b", re.IGNORECASE)
# 00-03 = "dini hari" ("dua malam" untuk 02.00 mengambang); band lain mengikuti
# _periode jalur legacy yang sudah teruji handset.
_PERIODE_DINI = ("dini hari", "dini hari", "dini hari", "dini hari")


def time_words_id(h24: int, m: int) -> str:
    """Jam 24-jam → sebutan lisan Indonesia: '10:00' → 'sepuluh pagi';
    '14:30' → 'dua siang lewat tiga puluh'; '02:00' → 'dua dini hari'."""
    h12 = h24 % 12 or 12
    periode = _PERIODE_DINI[h24] if 0 <= h24 < 4 else _periode(h24)
    out = f"{_int_to_words(h12)} {periode}"
    if m:
        out += f" lewat {_int_to_words(m)}"
    return out


def hours_to_speech(text: str) -> str:
    """Jam buka digit → kata alami, teks lain utuh: "10.00 – 22.00 WITA,
    setiap hari" → "sepuluh pagi sampai sepuluh malam WITA, setiap hari";
    "Buka 24 jam" → "Buka dua puluh empat jam". Rentang lintas tengah malam
    ("22.00-02.00") ikut terbaca. Pola tak terbaca dibiarkan apa adanya
    (jangan menebak)."""
    if not text:
        return text
    out = _HOURS24_RE.sub("dua puluh empat jam", text)
    out = _HOURS_RANGE_RE.sub(
        lambda m: (f"{time_words_id(int(m.group(1)), int(m.group(2)))} sampai "
                   f"{time_words_id(int(m.group(3)), int(m.group(4)))}"),
        out,
    )
    return _TIME_RE.sub(lambda m: time_words_id(int(m.group(1)), int(m.group(2))), out)
