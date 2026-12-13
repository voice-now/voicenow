"""Number, price and magnitude → spoken words (Indonesian and English).

Part of the :mod:`src.prompts.tts` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re


_UNITS = [
    "", "satu", "dua", "tiga", "empat", "lima",
    "enam", "tujuh", "delapan", "sembilan",
]
_TEENS = [
    "sepuluh", "sebelas", "dua belas", "tiga belas", "empat belas",
    "lima belas", "enam belas", "tujuh belas", "delapan belas", "sembilan belas",
]
_TENS = [
    "", "", "dua puluh", "tiga puluh", "empat puluh", "lima puluh",
    "enam puluh", "tujuh puluh", "delapan puluh", "sembilan puluh",
]


def _three_digits_to_words(n: int) -> str:
    if n == 0:
        return ""
    parts: list[str] = []
    hundreds, remainder = divmod(n, 100)
    if hundreds == 1:
        parts.append("seratus")
    elif hundreds > 1:
        parts.append(f"{_UNITS[hundreds]} ratus")
    if 0 < remainder < 10:
        parts.append(_UNITS[remainder])
    elif 10 <= remainder < 20:
        parts.append(_TEENS[remainder - 10])
    elif remainder >= 20:
        tens, ones = divmod(remainder, 10)
        parts.append(_TENS[tens] if ones == 0 else f"{_TENS[tens]} {_UNITS[ones]}")
    return " ".join(parts)


def _int_to_words(n: int) -> str:
    if n == 0:
        return "nol"
    parts: list[str] = []
    for value, name in (
        (1_000_000_000_000, "triliun"),
        (1_000_000_000, "miliar"),
        (1_000_000, "juta"),
        (1_000, "ribu"),
    ):
        if n >= value:
            count, n = divmod(n, value)
            if name == "ribu" and count == 1:
                parts.append("seribu")
            else:
                parts.append(f"{_three_digits_to_words(count)} {name}")
    if n > 0:
        parts.append(_three_digits_to_words(n))
    return " ".join(parts)


def rupiah_to_words(angka: str) -> str:
    """'1.500.000' → 'satu juta lima ratus ribu rupiah'.

    '1,5' (desimal, tanpa titik — gaya '1,5 juta') → 'satu koma lima';
    satuan ('juta' dsb.) ikut dari teks LLM. Koma sen di rupiah penuh
    ('1.500.000,00') dibuang — lama membersihkan koma langsung membuat
    1.500.000,00 terbaca 150 juta.
    """
    s = angka.strip()
    if "," in s and "." not in s:
        int_part, _, frac = s.partition(",")
        words = _int_to_words(int(int_part)) if int_part else "nol"
        if frac:
            words += " koma " + " ".join(_UNITS[int(d)] for d in frac)
        return words
    cleaned = s.replace(".", "").split(",")[0]
    return f"{_int_to_words(int(cleaned))} rupiah"


_MAGNITUDE = ("ribu", "juta", "miliar", "triliun")


def _rupiah_with_magnitude(m: "re.Match[str]") -> str:
    """Satuan dulu, mata uang belakangan: 'Rp 350 ribu' -> 'tiga ratus lima puluh ribu rupiah'."""
    words = rupiah_to_words(m.group(1))
    mag = (m.group(2) or "").strip()
    if not mag:
        return words
    base = words[: -len(" rupiah")] if words.endswith(" rupiah") else words
    return f"{base} {mag} rupiah"


# VP-03: number-to-words Inggris minimal (hingga triliun, presisi cukup utk
# nominal rupiah bulat) — dipakai HANYA saat lang="en". Kalimat EN tidak
# dikonversi ke kata Indonesia (F9); MiniMax + language_boost "English" membaca
# digit dengan benar (F3), jadi yang diucapkan kata Inggris hanya pola Rp/IDR.
_EN_UNITS = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_EN_TEENS = ["ten", "eleven", "twelve", "thirteen", "fourteen",
             "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_EN_MAG = {"ribu": "thousand", "juta": "million", "miliar": "billion", "triliun": "trillion"}


def _en_two_digits(n: int) -> str:
    if n < 10:
        return _EN_UNITS[n]
    if n < 20:
        return _EN_TEENS[n - 10]
    tens, ones = divmod(n, 10)
    return _EN_TENS[tens] if ones == 0 else f"{_EN_TENS[tens]}-{_EN_UNITS[ones]}"


def _en_three_digits(n: int) -> str:
    if n == 0:
        return ""
    hundreds, remainder = divmod(n, 100)
    parts: list[str] = []
    if hundreds:
        parts.append(f"{_EN_UNITS[hundreds]} hundred")
    if remainder:
        parts.append(_en_two_digits(remainder))
    return " ".join(parts)


def _en_int_to_words(n: int) -> str:
    if n == 0:
        return "zero"
    parts: list[str] = []
    for value, name in (
        (1_000_000_000_000, "trillion"),
        (1_000_000_000, "billion"),
        (1_000_000, "million"),
        (1_000, "thousand"),
    ):
        if n >= value:
            count, n = divmod(n, value)
            parts.append(f"{_en_three_digits(count)} {name}")
    if n > 0:
        parts.append(_en_three_digits(n))
    return " ".join(parts)


def _en_rupiah_to_words(angka: str) -> str:
    """Nominal Rp gaya apa pun -> kata Inggris + ' rupiah'.

    '2.000.000' (titik ribuan) / '2,000,000' (koma ribuan) -> 'two million
    rupiah'; desimal '1,5' -> 'one point five rupiah'; sen koma gaya ID
    ('1.500.000,00') dibuang — sama seperti rupiah_to_words.
    """
    s = angka.strip()
    if not s:
        return "rupiah"
    if "," in s and "." in s:
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{1,2}", s):  # gaya EN "1,500,000.50"
            int_part, _, frac = s.replace(",", "").partition(".")
            words = _en_int_to_words(int(int_part))
            if frac:
                words += " point " + " ".join(_EN_UNITS[int(d)] for d in frac)
            return words + " rupiah"
        # gaya ID "1.500.000,00" — sen dibuang, sama seperti jalur Indonesia
        return f"{_en_int_to_words(int(s.replace('.', '').split(',')[0]))} rupiah"
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", s):  # ribuan koma gaya EN "2,000,000"
        s = s.replace(",", "")
    elif "," in s:  # desimal koma "1,5" -> point
        int_part, _, frac = s.partition(",")
        words = _en_int_to_words(int(int_part)) if int_part else "zero"
        if frac:
            words += " point " + " ".join(_EN_UNITS[int(d)] for d in frac)
        return words + " rupiah"
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):  # ribuan titik gaya ID "2.000.000"
        s = s.replace(".", "")
    elif "." in s:  # desimal titik "1.5" -> point
        int_part, _, frac = s.partition(".")
        words = _en_int_to_words(int(int_part)) if int_part else "zero"
        if frac:
            words += " point " + " ".join(_EN_UNITS[int(d)] for d in frac)
        return words + " rupiah"
    return f"{_en_int_to_words(int(s))} rupiah"


def _rupiah_with_magnitude_en(m: "re.Match[str]") -> str:
    """Padanan Inggris _rupiah_with_magnitude: 'Rp 350 ribu' -> 'three hundred fifty thousand rupiah'."""
    words = _en_rupiah_to_words(m.group(1))
    mag = (m.group(2) or "").strip()
    if not mag:
        return words
    base = words[: -len(" rupiah")] if words.endswith(" rupiah") else words
    return f"{base} {_EN_MAG[mag]} rupiah"

# VP-03 (F9): ribuan ber-spasi ("Rp 2 000" dibaca MiniMax jadi "dua rupiah 000").
# Semua grup WAJIB tepat 3 digit — "2 3" / "15 01" tidak boleh ikut disatukan.
# Jalur Rp/IDR disatukan tanpa pemisah (lalu jalur rule Rp biasa); jalur tanpa
# prefix dipetakkan ke titik-ribuan (lalu jalur rule ribuan-titik lama).
_SPACE_TH_RP_RE = re.compile(r"((?:Rp|IDR)\s?)(\d{1,3}(?: \d{3})+)\b")
_SPACE_TH_UNIT_RE = re.compile(
    r"\b(\d{1,3}(?: \d{3})+)(?=\s(?:ribu|juta|miliar|triliun|rupiah)\b)"
)

_RP_RE = re.compile(r"(?:Rp|IDR)\s?([\d.,]*\d)(\s*(?:ribu|juta|miliar|triliun))?")
_TH_RUPIAH_RE = re.compile(r"\b(\d{1,3}(?:\.\d{3})+)\s?rupiah\b")


def spell_rupiah(text: str) -> str:
    """HANYA nominal rupiah → kata Indonesia, untuk teks yang masuk ke model S2S
    (INFO INTI, hasil search): "Rp45.000" → "empat puluh lima ribu rupiah".

    Handset 20 Okt (call_1792507877): Omni menyalin "Rp45.000" apa adanya lalu
    membacanya Inggris/digit ("4 0 0 0"). Kode/jam/tanggal tidak disentuh —
    beda dengan normalize_for_tts penuh (jalur TTS legacy)."""
    text = _SPACE_TH_RP_RE.sub(lambda m: m.group(1) + m.group(2).replace(" ", ""), text)
    text = _RP_RE.sub(_rupiah_with_magnitude, text)
    return _TH_RUPIAH_RE.sub(lambda m: _int_to_words(int(m.group(1).replace(".", ""))) + " rupiah", text)
