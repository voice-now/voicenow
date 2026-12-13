"""Module selftest: ``python -m src.prompts.tts``.

Part of the :mod:`src.prompts.tts` split; the facade re-exports every name here.
"""
from __future__ import annotations

from src.prompts.parts.tts.markup import sanitize_tts_markup
from src.prompts.parts.tts.normalize import normalize_for_tts, tts_markup_allowed
from src.prompts.parts.tts.pauses import insert_natural_pauses
from src.prompts.parts.tts.time import _BULAN_ID


def _selftest() -> None:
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
