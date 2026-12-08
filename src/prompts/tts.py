"""Speech text normalization, currency-to-words and transcript cleanup.

Migrated from src/prompts.py in Task 2. Same behavior, new home.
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


# FIX-TTS-JAM: 24-jam -> sebutan lisan Indonesia. Tanpa aturan ini rule digit
# di bawah memecah "14.00" jadi "empat belas" + "nol" dan meninggalkan titiknya,
# yang dibaca MiniMax sebagai akhir kalimat (+51% durasi, terukur 7,21s vs 4,77s).
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3])[.:]([0-5]\d)\b")

# VP-03 (F9): ribuan ber-spasi ("Rp 2 000" dibaca MiniMax jadi "dua rupiah 000").
# Semua grup WAJIB tepat 3 digit — "2 3" / "15 01" tidak boleh ikut disatukan.
# Jalur Rp/IDR disatukan tanpa pemisah (lalu jalur rule Rp biasa); jalur tanpa
# prefix dipetakkan ke titik-ribuan (lalu jalur rule ribuan-titik lama).
_SPACE_TH_RP_RE = re.compile(r"((?:Rp|IDR)\s?)(\d{1,3}(?: \d{3})+)\b")
_SPACE_TH_UNIT_RE = re.compile(
    r"\b(\d{1,3}(?: \d{3})+)(?=\s(?:ribu|juta|miliar|triliun|rupiah)\b)"
)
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


SOUND_TAGS = frozenset({"(laughs)", "(chuckle)", "(coughs)", "(clear-throat)", "(groans)", "(breath)", "(pant)", "(inhale)", "(exhale)", "(gasps)", "(sniffs)", "(sighs)", "(snorts)", "(burps)", "(lip-smacking)", "(humming)", "(hissing)", "(emm)", "(sneezes)"})

# NF-01 D3: marker "info penting" untuk anchor pause — kata, bukan digit,
# karena normalize_for_tts sudah mengubah digit jadi kata sebelum fungsi ini.
_PAUSE_INFO_RE = re.compile(
    r"\b(rupiah|ribu|juta|miliar|triliun|persen|menit|jam|tanggal|gratis"
    r"|thousand|million|billion|trillion|percent|minutes?|free)\b",
    re.IGNORECASE,
)


def tts_markup_allowed() -> bool:
    """Omni handles delivery natively; text must not contain vendor markup."""
    return False


def sanitize_tts_markup(text: str, allow_tags: bool | None = None) -> str:
    if allow_tags is None:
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


if __name__ == "__main__":
    r1 = normalize_for_tts("Harga Rp 350.000 per malam")
    assert "tiga ratus lima puluh ribu rupiah" in r1, r1

    r2 = normalize_for_tts("Nomor 081234567890")
    assert "0 8 1 2 3 4 5 6 7 8 9 0" in r2, r2

    # FIX-RUPIAH: harga TANPA prefix Rp (akar laporan "satu rupiah,5")
    r3 = normalize_for_tts("harga Deluxe Room 1.500.000 per malam")
    assert "satu juta lima ratus ribu rupiah" in r3, r3
    assert "1.500.000" not in r3

    # 'rupiah' sudah mengikuti → tidak dobel
    r4 = normalize_for_tts("harganya 1.500.000 rupiah ya")
    assert r4 == "harganya satu juta lima ratus ribu rupiah ya", r4

    # koma desimal '1,5 juta' → 'satu koma lima juta' (bukan 15 rupiah)
    r5 = normalize_for_tts("Rp 1,5 juta per malam")
    assert "satu koma lima juta" in r5, r5
    assert "lima belas" not in r5

    # koma sen tidak merusak nominal
    r6 = normalize_for_tts("Rp 1.500.000,00")
    assert "satu juta lima ratus ribu rupiah" in r6, r6
    assert "ratus juta" not in r6

    # prefix Rp lama tetap jalan + koma klausa tidak termakan
    r7 = normalize_for_tts("Rp 1.500.000, termasuk sarapan")
    assert "satu juta lima ratus ribu rupiah, termasuk sarapan" == r7.strip(), r7

    # FIX-DIGIT: digit berdiri sendiri dibaca Indonesia, bukan "two"/"four"
    r8 = normalize_for_tts(
        "Deluxe untuk 2 orang, satu koma lima juta per malam. Private Pool Villa untuk 4."
    )
    assert "untuk dua orang" in r8, r8
    assert "untuk empat" in r8, r8
    assert "two" not in r8 and "four" not in r8
    assert "2 orang" not in r8

    # tanggal 2 digit ikut terbaca Indonesia
    r9 = normalize_for_tts("tanggal 15 Agustus untuk 3 malam")
    assert "lima belas agustus" in r9.lower(), r9
    assert "tiga malam" in r9, r9

    # telepon tetap digit ter-spasi (rule jalan setelah digit-standalone)
    assert "0 8 1 2 3 4 5 6 7 8 9 0" in normalize_for_tts("Nomor 081234567890")

    # FIX-SLASH: "/malam" → " per malam" (MiniMax melewatkan slash tanpa suara)
    r10 = normalize_for_tts("satu koma lima juta/malam")
    assert "satu koma lima juta per malam" in r10, r10
    r11 = normalize_for_tts("harga 500.000/orang")
    assert "lima ratus ribu rupiah per orang" in r11, r11
    # "dan/atau" bukan harga-per-satuan — tidak boleh jadi "dan per atau"
    assert "dan/atau" in normalize_for_tts("transfer dan/atau e-wallet")

    # TTS28-02: sanitizer markup — polaritas, whitelist, pause, dedup, no double space, no raise
    assert sanitize_tts_markup("(breath) halo", allow_tags=True) == "(breath) halo"
    assert sanitize_tts_markup("(breath) halo", allow_tags=False) == "halo"
    assert sanitize_tts_markup("halo (tertawa) dunia", allow_tags=True) == "halo dunia"
    assert sanitize_tts_markup("halo (tertawa) dunia", allow_tags=False) == "halo dunia"
    assert sanitize_tts_markup("halo <#0.5#> dunia", allow_tags=False) == "halo dunia"
    assert sanitize_tts_markup("halo <#0.5#> dunia", allow_tags=True) == "halo <#0.5#> dunia"
    assert "<#2#>" in sanitize_tts_markup("a <#2#> b", allow_tags=True)
    assert "<#0.005#>" not in sanitize_tts_markup("a <#0.005#> b", allow_tags=True)
    assert sanitize_tts_markup("a <#0.005#> b", allow_tags=True).strip() == "a b"
    assert sanitize_tts_markup("halo <#0.3#> <#0.5#> dunia", allow_tags=True).count("<#") == 1
    assert sanitize_tts_markup("halo <#0.3#> <#0.5#> dunia", allow_tags=True) == "halo <#0.3#> dunia"
    assert "  " not in sanitize_tts_markup("halo  (breath)  dunia", allow_tags=False)
    assert "  " not in sanitize_tts_markup("halo <#0.5#>  dunia", allow_tags=False)
    # kurung non-pola aman — _tag_pat hanya [a-z-]{0,19} tanpa spasi/colon, jadi "(catatan: ...)" tidak ter-strip
    assert "(hello world)" in sanitize_tts_markup("(hello world)", allow_tags=False)
    assert "(Hello)" in sanitize_tts_markup("(Hello)", allow_tags=True)
    assert sanitize_tts_markup("(catatan: harga belum termasuk pajak)", allow_tags=False) == "(catatan: harga belum termasuk pajak)"
    # tts_markup_allowed tidak raise
    try:
        r = tts_markup_allowed()
        assert isinstance(r, bool)
    except Exception as e:
        assert False, f"tts_markup_allowed raised {e}"

    # ---- FIX-TTS (2026-09-02): regresi dari panggilan uji 23:18-23:20 ----

    # 1a. Jam. Sebelumnya "14.00" -> "empat belas.nol": titiknya dibaca MiniMax
    # sebagai akhir kalimat, durasi +51% (7,21s vs 4,77s, terukur via t2a_v2).
    r12 = normalize_for_tts("check-in 14.00, check-out 12.00")
    assert r12 == "check-in dua siang, check-out dua belas siang", r12
    assert "nol" not in r12
    assert normalize_for_tts("check-in jam 14:00") == "check-in jam dua siang"
    assert "lewat tiga puluh" in normalize_for_tts("pukul 14.30")
    assert "sembilan pagi" in normalize_for_tts("buka 09.00")
    assert "tujuh malam" in normalize_for_tts("tutup 19.00")
    # jam TIDAK boleh memakan pemisah ribuan (3 digit, bukan 2)
    assert "satu juta lima ratus ribu rupiah" in normalize_for_tts("Rp 1.500.000")

    # 1b. Satuan mata uang. Sebelumnya "Rp 350 ribu" -> "...rupiah ribu".
    r13 = normalize_for_tts("Antar-jemput bandara Rp 350 ribu")
    assert r13 == "Antar-jemput bandara tiga ratus lima puluh ribu rupiah", r13
    assert "rupiah ribu" not in r13
    # dua penulisan harga yang sama harus konvergen ke bunyi yang sama
    assert normalize_for_tts("Rp350 ribu") == normalize_for_tts("Rp 350.000")
    assert "satu koma lima juta rupiah" in normalize_for_tts("Rp 1,5 juta")

    # 1c. Markdown — templates.py:21 melarangnya tapi LLM tetap mengeluarkannya.
    md = ("Nah, ini perbandingannya ya, Kak:  \n"
          "- **Deluxe Villa**: dua orang  \n"
          "- **Private Pool Villa**: empat orang  \n\n"
          "Mau cek salah satu dulu?")
    r14 = sanitize_tts_markup(md, allow_tags=True)
    assert "*" not in r14 and "\n" not in r14, r14
    assert "Kak: Deluxe Villa" in r14, r14
    assert r14.endswith("Mau cek salah satu dulu?"), r14
    # hyphen di TENGAH kata tidak boleh ikut terbuang
    assert "Antar-jemput" in sanitize_tts_markup("Antar-jemput bandara", allow_tags=False)
    # sound tag tetap lolos setelah pembersihan markdown
    assert sanitize_tts_markup("- **halo** (breath) dunia", allow_tags=True) == "halo (breath) dunia"

    # ---- VP-03: normalisasi sadar bahasa + pola baru + pause ----

    # F9 contoh persis (EN): JANGAN konversi angka ke kata Indonesia — digit
    # dibiarkan utk MiniMax + language_boost "English" (F3). Teks harus utuh.
    en1 = normalize_for_tts(
        "Your booking is confirmed for 2 guests, total is 2000 rupiah.", lang="en"
    )
    assert en1 == "Your booking is confirmed for 2 guests, total is 2000 rupiah.", en1
    assert "dua" not in en1 and "ribu" not in en1, en1
    en2 = normalize_for_tts("March 15 at 2 PM", lang="en")
    assert en2 == "March 15 at 2 PM", en2
    assert "lima belas" not in en2 and "dua" not in en2, en2

    # lang="en": pola Rp/IDR tetap diucapkan — dalam kata INGGRIS
    assert normalize_for_tts("Rp 2.000.000", lang="en") == "two million rupiah"
    assert normalize_for_tts("IDR 2,000,000", lang="en") == "two million rupiah"
    assert normalize_for_tts("total is Rp 2 000", lang="en") == "total is two thousand rupiah"
    assert normalize_for_tts("Rp 1,5", lang="en") == "one point five rupiah"
    assert normalize_for_tts("Rp 350 ribu", lang="en") == "three hundred fifty thousand rupiah"
    assert normalize_for_tts("Rp 1.250.000.000", lang="en") == "one billion two hundred fifty million rupiah"
    # NF-03: magnitude tanpa prefix Rp di kalimat EN — digit+satuan ID → kata EN
    assert normalize_for_tts("The price is 200 ribu rupiah", lang="en") == "The price is two hundred thousand rupiah", normalize_for_tts("The price is 200 ribu rupiah", lang="en")
    assert normalize_for_tts("It costs 2 juta", lang="en") == "It costs two million"
    assert normalize_for_tts("about 1,5 juta rupiah", lang="en") == "about one million five hundred thousand rupiah"
    # digit tanpa satuan ID tetap dibiarkan (F3 — boost English yang membaca)
    assert normalize_for_tts("a 14-day notice", lang="en") == "a 14-day notice"
    # EN: telepon tetap digit-per-digit; slash unit tetap " per "
    assert "0 5 5 5 1 2 3 4 5 6 7" in normalize_for_tts("call 05551234567", lang="en")
    assert " per malam" in normalize_for_tts("Rp 500.000/malam", lang="en")

    # VP-03 ID: ribuan ber-spasi disatukan sebelum rule lama
    assert normalize_for_tts("Rp 2 000") == "dua ribu rupiah"
    assert normalize_for_tts("Rp 2 000 000") == "dua juta rupiah"
    assert "satu juta lima ratus ribu rupiah" in normalize_for_tts("harga 1 500 000 rupiah")
    # "2 3" TIDAK disatukan (syarat grup 3 digit semua) — digit terpisah biasa
    r_sp = normalize_for_tts("2 3 rupiah")
    assert "dua tiga rupiah" in r_sp and "." not in r_sp, r_sp

    # VP-03 ID: tanggal slash setelah kata "tanggal" -> bulan Indonesia penuh
    r_t = normalize_for_tts("tanggal 15/01/2026")
    assert "Januari 2026" in r_t and "/" not in r_t, r_t
    # hari diucapkan sesuai konvensi lama (bandingkan assert "tanggal 15 Agustus")
    assert "lima belas Januari 2026" in r_t, r_t
    assert normalize_for_tts("tanggal 5/3") == "tanggal lima Maret"
    # tanggal tak valid (bulan 13) -> jangan tebak, biarkan tanpa nama bulan
    r_bad = normalize_for_tts("tanggal 15/13/2026")
    assert not any(b in r_bad for b in _BULAN_ID[1:]), r_bad
    # tanpa kata "tanggal" tidak disentuh (perilaku lama terkunci — batas spesifikasi)
    assert normalize_for_tts("15/01/2026") == "lima belas/satu/2026"

    # insert_natural_pauses — deterministik, testable offline via allow_markup
    p1 = insert_natural_pauses("Sebentar ya, saya cek dulu.", allow_markup=True)
    assert p1 == "Sebentar ya, <#0.3#> saya cek dulu.", p1
    p2 = insert_natural_pauses("Halo, Kak, mau pesan, atau tanya dulu", allow_markup=True)
    assert p2 == "Halo, Kak, mau pesan, <#0.3#> atau tanya dulu", p2  # koma TERAKHIR, maks 1
    p3 = insert_natural_pauses("Sebentar... saya cek dulu ya", allow_markup=True)
    assert p3 == "Sebentar... <#0.5#> saya cek dulu ya", p3  # ellipsis -> 0.5
    assert insert_natural_pauses("Terima kasih", allow_markup=True) == "Terima kasih"
    assert insert_natural_pauses("Halo, <#0.5#> dunia", allow_markup=True) == "Halo, <#0.5#> dunia"
    assert insert_natural_pauses("Halo, dunia", allow_markup=False) == "Halo, dunia"
    assert insert_natural_pauses("Halo, ", allow_markup=True) == "Halo, "
    assert isinstance(insert_natural_pauses("Halo, dunia"), str)  # jalur env default tak raise
    cleaned = sanitize_tts_markup(
        insert_natural_pauses("Sebentar ya, saya cek.", allow_markup=True),
        allow_tags=True,
    )
    assert cleaned.count("<#") == 1 and "<#0.3#>" in cleaned, cleaned

    # NF-01 D3: anchor pause pindah ke koma yang menuntun info penting
    p4 = insert_natural_pauses(
        "Baik, harganya satu juta lima ratus ribu rupiah, bisa saya bantu lagi",
        allow_markup=True,
    )
    assert p4 == "Baik, <#0.3#> harganya satu juta lima ratus ribu rupiah, bisa saya bantu lagi", p4
    # tanpa marker info → perilaku lama (koma terakhir)
    p5 = insert_natural_pauses("Sebentar ya, saya cek dulu.", allow_markup=True)
    assert p5 == "Sebentar ya, <#0.3#> saya cek dulu.", p5
    # EN marker
    p6 = insert_natural_pauses(
        "Sure, the Pro plan is two hundred ninety-nine thousand rupiah per month.",
        allow_markup=True,
    )
    assert p6 == "Sure, <#0.3#> the Pro plan is two hundred ninety-nine thousand rupiah per month.", p6

    # NF-01 D4: sanitizer simbol — em dash → koma, … → "...", kutip keriting,
    # emoji, asterisk tunggal, heading, tilde; hyphen tengah kata tetap aman
    s1 = sanitize_tts_markup("Kabar baik — paket Pro tersedia", allow_tags=False)
    assert s1 == "Kabar baik, paket Pro tersedia", s1
    assert "—" not in sanitize_tts_markup("Halo — dunia", allow_tags=True)
    s2 = sanitize_tts_markup("Sebentar… saya cek dulu", allow_tags=False)
    assert "…" not in s2 and "..." in s2, s2
    s3 = sanitize_tts_markup("\u201charga\u201d dan \u2018catatan\u2019", allow_tags=False)
    assert '"' in s3 and "'" in s3 and "\u201c" not in s3, s3
    s4 = sanitize_tts_markup("Halo \U0001F600 dunia ~ ok", allow_tags=False)
    assert "\U0001F600" not in s4 and "~" not in s4 and "Halo" in s4 and "dunia" in s4, s4
    assert "*" not in sanitize_tts_markup("harga * spesial", allow_tags=False)
    assert "#" not in sanitize_tts_markup("## Judul\nisi", allow_tags=False).split("\n")[0]
    assert "Antar-jemput" in sanitize_tts_markup("Antar-jemput bandara", allow_tags=False)
    # pause markup <#x#> tidak jadi korban rule heading/asterisk
    assert "<#0.3#>" in sanitize_tts_markup("a <#0.3#> b", allow_tags=True)

    print("[prompts.tts] ALL ASSERTIONS PASSED")
