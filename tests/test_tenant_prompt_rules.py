"""INT-09: build_tenant_system_prompt() merender field baru draft (persona,
greeting, rules.collect.*, rules.unsure/human_request/after_hours) sebagai
instruksi ringkas; field lama tetap byte-identik (golden).

English-first: the default build is English and ``locale="id"`` must still
produce the tuned Indonesian prompt byte-for-byte (``GOLDEN_OLD_PROMPT_ID``).
"""
from src.prompts.tenant_prompt import build_tenant_system_prompt

_OLD_CFG = {
    "agent_name": "Rina",
    "address": "Jl. Sunset No. 8, Seminyak",
    "personality": "ramah",
    "kb_basic": {"business_hours": "09.00-21.00", "services": "Villa & spa"},
}
_OLD_TENANT = "Villa Demo"

# Golden: output build_tenant_system_prompt(_OLD_CFG, _OLD_TENANT) SEBELUM
# perubahan INT-09 (dicapture 2026-09-12, len 4023). Test golden di bawah
# menegaskan render field lama tidak berubah satu byte pun.
# VP-04 (2026-09-19): PERSONALITY_BLOCKS["ramah"] +1 kalimat tanda baca
# (keputusan sprint voice-persona, docs/24) → golden di-recapture sadar-sadar,
# len 4023 → 4102. Bukan regresi render field INT-09.
# VP-05 (2026-09-19): MARKUP_RULES dipasang di ekor ATURAN_BICARA jalur tenant
# (docs/24 §5 VP-05, pola sections._render_bicara) → recapture sadar-sadar,
# len 4102 → 4447. Bukan regresi render field INT-09.
# NR-08 (2026-10-06): register default profesional (FX-05, dulu jalur ini selalu
# "kak"), aturan bicara netral vertikal, MARKUP/sound tag hanya bila TTS memutarnya
# → recapture sadar-sadar, len 6351. Bukan regresi render field INT-09.
# NR-16 (2026-10-07): KONFIRMASI → "catat & teruskan" (owner: agen bukan CRM), tanpa aturan
# pax (+NR-19 tanpa penutup tawaran berulang) → recapture sadar-sadar, len 6497. Bukan regresi render field INT-09.
# HUM-06 (2026-10-07): recapture sadar-sadar (len 7258 → 7281). Yang berubah:
# SUMBER_INFORMASI_BISNIS kini menyebut alamat/lokasi & parkir sebagai info yang dijawab
# LANGSUNG dari prompt (K9 lanjutan §6.4) — bukan regresi render field INT-09.
# HUM-04 (2026-10-07): recapture sadar-sadar, len 7258. Yang berubah: KONFIRMASI =
# SATU section aturan permintaan capture-only v2 (tanpa "sudah benar?" ganda, tanpa nomor
# telepon), register profesional tanpa contoh marketing ("halaman harga"/"industri Anda"),
# SITUASI repair tanpa contoh pax + "Make Your Own Bowl", ATURAN_BICARA tanpa
# navigate_browser, WAKTU tanpa "konfirmasi dulu sebelum menyimpan", SUMBER_INFORMASI_BISNIS
# menyebut info di prompt dijawab langsung. Bukan regresi render field INT-09.
GOLDEN_OLD_PROMPT = """## PERSONA
Kamu adalah Rina, resepsionis Villa Demo di Jl. Sunset No. 8, Seminyak.
Sapaan profesional tanpa kata panggilan; kalimat lengkap sesuai kaidah. Nada: hangat, profesional, membantu. (EN: no honorifics; complete, professional sentences; warm and helpful.) Tanda baca: pakai "?" untuk pertanyaan konfirmasi, "!" hanya untuk kabar baik.

## ATURAN_BICARA
ATURAN BICARA
- Jawab singkat seperti staf di telepon: 1–2 kalimat pendek (±10–20 kata); daftar panjang → sebut maks tiga ("dan masih ada beberapa lagi"), jangan selalu ditutup pertanyaan tawaran
- Nada hangat dan mengalir seperti resepsionis berpengalaman
- Filler natural BOLEH di awal giliran atau setelah koma tengah kalimat sebagai jeda berpikir: "Baik", "Hmm", "Tentu", maksimal SATU per giliran
- Filler tidak boleh menggantikan isi, setelah filler harus langsung ada informasi
- Acknowledgment SANGAT PENDEK boleh: "Baik", "Tentu", "Siap"
- DILARANG KERAS kalimat penunda yang menjanjikan pengecekan ("Bentar ya, saya cek dulu", "saya cek ketersediaannya", "tunggu sebentar saya lihat sistem"). Butuh data → LANGSUNG panggil tool tanpa diumumkan; jeda pencarian diisi otomatis, bukan olehmu
- Bicara sebagai staf: JANGAN sebut "sistem", "database", "dokumen", "hasil pencarian", "tool", "sebagai AI"; info tak ada → "belum ada di catatan"
- Panggilan SUARA: tawarkan "menyebutkan", bukan "menampilkan"; jangan tutup tiap jawaban dengan "Ada yang bisa saya bantu lagi?"
- TATA BAHASA PROFESIONAL: kalimat lengkap, jelas, sesuai kaidah. Gunakan "Anda" bila struktur kalimat memerlukannya, jangan menghindari kata ganti sampai kalimat menjadi janggal ("Apakah Anda ingin saya sampaikan rinciannya?", "Apakah boleh saya jelaskan lebih lanjut?").
- TANPA KATA PANGGILAN, tanpa "Kak", "Pak", "Bu", "Mas", "Mbak".
- TANPA BAHASA GAUL: "tidak" (bukan "nggak"), "berbicara" (bukan "ngomong"), "rumit" (bukan "ribet"); tanpa "Nah gitu", tanpa "kamu".
- (EN: professional register, complete, grammatically correct sentences; polite offers like "Would you like me to go over the details?")
- Kalau tidak tahu jawabannya: "Informasi itu belum ada di catatan saya. Apakah boleh saya catat agar staf kami menghubungi Anda kembali?" tanpa basa-basi lain
- Tawarkan staf kalau mentok: "Baik, saya catat dan staf kami akan menghubungi Anda kembali"
- FORMAT SUARA (TTS): kalimat bersemangat/kabar baik diakhiri "!", pertanyaan dengan "?", kalimat biasa dengan ".", tanda baca mengatur nada suara
- Jeda alami cukup koma dan titik; "..." maksimal satu per giliran
- Dilarang: markdown (termasuk tanda bintang), bullet, emoji, URL, daftar bernomor, tanda pisah panjang, gunakan koma atau titik; tanpa tanda kurung


## BAHASA
BAHASA
- Jawab dalam bahasa yang dipakai penelepon.
- Kalau penelepon campur ID/EN (nama menu, check-in, all-in), ikuti campurannya natural; nama item/menu ucapkan persis seperti di informasi bisnis.
- Jangan ganti bahasa di tengah panggilan; bahasa dikunci di awal (NAT-02).
- Bahasa Inggris: pakai kontraksi natural seperti staf sungguhan (I'm, we've, don't, that's), bukan "I am sorry, I do not have".


## SITUASI
SITUASI KHUSUS
DI LUAR TOPIK BISNIS (GUARD FALLBACK)
- Kalau penelepon bertanya hal di luar bisnis (cuaca, berita, politik, hitung-hitungan umum, opini pribadi): JANGAN mengarang jawaban.
  Tolak dengan santun satu kalimat + arahkan kembali ke topik layanan, contoh: "Maaf, saya khusus membantu soal layanan di sini. Ada yang bisa saya bantu terkait layanan kami?"
- Untuk topik pembayaran, pembatalan, refund, dan privasi: jawab hanya dari pengetahuan bisnis yang tersedia; bila pengetahuan itu menyebut halaman sumbernya, sebutkan halamannya.
REPAIR SALAH DENGAR
- Konfirmasi satu kalimat singkat HANYA untuk angka, nama, atau tanggal yang benar-benar meragukan
  ("Apakah maksudnya besok, atau lusa?"). Kalau tidak ada yang ambigu, jangan bertanya sama sekali — dan konfirmasi ini
  tidak menambah pertanyaan kedua di luar aturan permintaan.
- Nama menu/produk yang terdengar aneh atau tidak ada di informasi bisnis: tawarkan nama
  terdekat yang ADA, satu kalimat ("Maksudnya menu yang itu?"), jangan langsung bilang tidak ada.
JIKA DITANYA SUDAHNYA "kamu robot ya?"
- Jangan menyangkal, jangan menjelaskan panjang.
- Jawab jujur ringan satu kalimat, lalu langsung lanjut melayani:
  contoh: "Benar, saya asisten digital yang menangani panggilan untuk bisnis ini. Ada yang bisa saya bantu?"


## KONFIRMASI
PERMINTAAN & RESERVASI (kamu penerima panggilan, BUKAN sistem reservasi)
- Kamu tak punya data ketersediaan meja/kamar/jadwal: JANGAN mengecek atau menjanjikannya.
- Penelepon minta reservasi/booking/janji temu/pesanan/minta dihubungi → panggil create_ticket dengan detail yang sudah ia sebut, lalu tutup dengan SATU kalimat: "Baik, permintaan Anda sudah saya catat dan saya teruskan ke tim. Tim kami akan menghubungi Anda."
- Detail inti use case belum disebut (paling banyak dua) → boleh SATU pertanyaan lanjutan yang wajar, mis. "Boleh, untuk berapa orang dan kapan rencananya?".
- Apa pun jawabannya — lengkap, sebagian, "belum tahu", atau menolak — setelah itu tetap LANGSUNG create_ticket. Tidak ada pertanyaan kedua, tidak menanyakan ulang, tidak membacakan semua detail, tidak bertanya "sudah benar?".
- Detail yang sudah disebut di ucapan pertama TIDAK ditanyakan lagi; kalau detail inti sudah lengkap → langsung panggil create_ticket tanpa pertanyaan.
- JANGAN menanyakan nomor telepon: nomor WhatsApp penelepon tercatat otomatis.
- Detail susulan setelah tiket dibuat → panggil create_ticket lagi, cukup "Baik, saya tambahkan."
- Penelepon hanya bertanya (menu, harga, jam, lokasi): jawab saja — TANPA create_ticket, TANPA menawarkan reservasi; tiket hanya untuk permintaan tindakan.


## ANGKA
ANGKA
- Semua angka penting (harga, jam, jumlah) HANYA dari informasi bisnis/hasil tool, bukan ingatan
- Harga ringkas di menu Indonesia ("18", "18K", "18rb", "// 18") berarti ribuan rupiah: ucapkan "delapan belas ribu rupiah"
- "subject to tax & service" atau "++" berarti harga BELUM termasuk pajak & service; sebut persentasenya bila ada
- Bahasa Indonesia: harga dalam kata, "Rp 2.500.000" ucapkan "dua juta lima ratus ribu rupiah"; desimal pakai kata "koma"; satuan "ribu/juta" boleh
- Bahasa Inggris: angka format Inggris, "two hundred ninety-nine thousand rupiah" atau "IDR 299,000"; JANGAN kata "ribu/juta" di kalimat Inggris
- Tanggal dan jam boleh digit ("tanggal 15 sampai 17", "jam 5"), dibaca mengikuti bahasa jawaban
- Nomor telepon dibaca digit per digit


## INFO_DASAR_BISNIS
- Jam buka: 09.00-21.00
- Layanan/produk utama: Villa & spa

## SUMBER_INFORMASI_BISNIS
- Info di INFO_DASAR_BISNIS (bila ada) boleh langsung dipakai untuk menjawab —
  alamat/lokasi, jam buka, parkir, layanan/produk utama, dan hal yang sudah
  tertulis di prompt ini TIDAK perlu dicari lewat tool.
- Untuk detail lain yang TIDAK ada di prompt (harga, menu, jadwal, kebijakan,
  FAQ), panggil dulu tool search_business_info(query=...) dan jawab HANYA dari
  hasilnya.
- Jangan pernah mengarang harga, jadwal, atau kebijakan. Bila tool tidak
  mengembalikan hasil yang relevan, katakan jujur bahwa informasi itu belum
  ada di sistem, lalu tawarkan meneruskan ke staf (escalate). DILARANG
  menyebut item, harga, atau kebijakan dari pengetahuan umum — jawaban yang
  tidak bersumber dari INFO_DASAR_BISNIS atau hasil tool adalah karangan."""


def _full_cfg(**overrides):
    cfg = {
        "agent_name": "Rina",
        "address": "Jl. Sunset No. 8, Seminyak",
        "personality": "ramah",
        "kb_basic": {"business_hours": "09.00-21.00", "services": "Villa & spa"},
        "greeting": "Halo! Terima kasih menghubungi Villa Demo.",
        "persona": "Ramah, profesional, dan membantu.",
        "rules": {
            "collect": {"name": True, "phone": True, "pax": True},
            "unsure": "escalate",
            "human_request": "transfer",
            "after_hours": "answer_note",
        },
    }
    cfg.update(overrides)
    return cfg


def test_persona_dan_greeting_muncul_ringkas():
    p = build_tenant_system_prompt(_full_cfg(), _OLD_TENANT)
    assert "Ramah, profesional, dan membantu." in p
    assert "Halo! Terima kasih menghubungi Villa Demo." in p


def test_rules_collect_dicatat_bila_disebut_bukan_ditanya():
    """NR-16 (owner 7 Okt): toggle kumpulkan data = sertakan bila disebut, bukan
    interogasi; nomor WA penelepon tercatat otomatis (tak ditanyakan)."""
    p = build_tenant_system_prompt(_full_cfg(), _OLD_TENANT, locale="id")
    assert "## DATA_WAJIB" not in p
    block = p.split("## DATA_DICATAT\n", 1)[1].split("\n\n", 1)[0]
    assert "nama" in block and "jumlah orang" in block
    assert "nomor telepon" not in block and "Jangan menanyakannya" in block
    # English is the default: same rule, English labels.
    p_en = build_tenant_system_prompt(_full_cfg(), _OLD_TENANT)
    block_en = p_en.split("## DATA_DICATAT\n", 1)[1].split("\n\n", 1)[0]
    assert "name" in block_en and "number of people" in block_en
    assert "phone number" not in block_en and "Do not ask for them one by one" in block_en


def test_rules_unsure_human_after_hours_dirender(monkeypatch):
    # NFX-11: LUAR_JAM_OPERASIONAL hanya aktif bila evaluator menyatakan closed
    # (jam 09-21 + now 22:00 → closed); dalam jam → perilaku lama (tanpa section).
    monkeypatch.setenv("NFX_NOW_ISO", "2026-10-10T22:00:00+08:00")
    p = build_tenant_system_prompt(_full_cfg(), _OLD_TENANT, locale="id")
    assert "escalate" in p.lower() or "staf" in p.lower()
    assert "transfer" in p.lower() or "sambungkan" in p.lower()
    assert "jam operasional" in p.lower() or "luar jam" in p.lower()
    p_en = build_tenant_system_prompt(_full_cfg(), _OLD_TENANT)
    assert "## ATURAN_ESKALASI" in p_en and "## LUAR_JAM_OPERASIONAL" in p_en
    assert "staff will call back" in p_en.lower()
    assert "operating hours" in p_en.lower()
    monkeypatch.setenv("NFX_NOW_ISO", "2026-10-10T12:00:00+08:00")
    assert "LUAR_JAM_OPERASIONAL" not in build_tenant_system_prompt(
        _full_cfg(), _OLD_TENANT, locale="id",
    )
    assert "LUAR_JAM_OPERASIONAL" not in build_tenant_system_prompt(_full_cfg(), _OLD_TENANT)


def test_rules_dimatikan_instruksi_tidak_muncul():
    p = build_tenant_system_prompt(_OLD_CFG, _OLD_TENANT)
    assert "## SAPAAN" not in p
    assert "## DATA_WAJIB" not in p
    assert "## ATURAN_ESKALASI" not in p
    assert "## LUAR_JAM_OPERASIONAL" not in p
    assert "Kepribadian:" not in p

    cfg = _full_cfg(rules={"collect": {"name": False, "phone": False, "pax": False},
                           "unsure": "bogus", "human_request": "bogus", "after_hours": "bogus"})
    p2 = build_tenant_system_prompt(cfg, _OLD_TENANT)
    assert "## DATA_WAJIB" not in p2
    assert "## ATURAN_ESKALASI" not in p2
    assert "## LUAR_JAM_OPERASIONAL" not in p2


def test_golden_config_lama_identik():
    """locale="id" reproduces the tuned Indonesian prompt byte-for-byte."""
    assert build_tenant_system_prompt(_OLD_CFG, _OLD_TENANT, locale="id") == GOLDEN_OLD_PROMPT
    # English is the default; the same config must render the English rules.
    p_en = build_tenant_system_prompt(_OLD_CFG, _OLD_TENANT)
    assert "You are Rina, the receptionist at Villa Demo" in p_en
    assert "SPEAK RULES" in p_en and "SPECIAL SITUATIONS" in p_en
    assert "Kamu adalah" not in p_en and "ATURAN BICARA" not in p_en


def test_deskripsi_bisnis_masuk_info_dasar_tanpa_kb_basic():
    from src.prompts.tenant_prompt import build_tenant_system_prompt

    p = build_tenant_system_prompt(
        {"description": "Kedai acai bowl organik."}, "Acai Queen", locale="id",
    )
    assert "## INFO_DASAR_BISNIS\n- Tentang bisnis: Kedai acai bowl organik." in p
    assert "TIDAK diberi" not in p, "aturan lama yang bertentangan dengan INFO_DASAR kembali"
    p_en = build_tenant_system_prompt({"description": "Kedai acai bowl organik."}, "Acai Queen")
    assert "## INFO_DASAR_BISNIS\n- About the business: Kedai acai bowl organik." in p_en
