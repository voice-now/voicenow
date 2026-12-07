"""CTX-03, blok konteks panggilan demo (data kaleng server-side).

Enum titik masuk (CTX-01) di-resolve DI SINI ke teks tetap — klien tidak
pernah mengirim teks bebas, jadi tidak ada permukaan prompt injection via
body /offer. Blok berisi FAKTA situasi + arah alur; aturan fakta persona
(tetap berlaku) melarang angka di luar prompt.

R7: frasa profesional sesuai kaidah — pola tawaran navigasi yang santun
("Apakah Anda ingin saya bawa ke halaman harga?").

locale fallback: id → en → None (prompt demo default Indonesia).
"""

from __future__ import annotations

CONTEXT_KEYS: tuple[str, ...] = ("hero", "booking", "pricing", "language", "use-case")

CONTEXT_BLOCKS: dict[str, dict[str, str]] = {
    "hero": {
        "id": (
            "KONTEKS PANGGILAN\n"
            "- Penelepon memulai panggilan dari halaman utama dan kemungkinan "
            "baru mengenal Voice Now.\n"
            "- Sapaan sudah memperkenalkan Voice Now dan menanyakan bidang "
            "bisnis penelepon. Begitu penelepon menyebutnya, jalankan alur "
            "persona: pahami bisnisnya, kaitkan manfaat, tawarkan roleplay.\n"
            "- Bila penelepon hanya membalas sapaan atau belum menyebut "
            "bisnisnya, tanyakan lagi dengan ramah bidang bisnisnya; bila ia "
            "bertanya hal lain, jawab dulu.\n"
            "- Kualitas suara dan kecepatan respons saat ini adalah bukti "
            "utamanya.\n"
            "- Halaman utama berisi: klaim hemat sekitar sembilan koma delapan "
            "juta per bulan beserta cara hitungnya, dua pekerjaan resepsionis "
            "(telepon di semua paket, chat di Pro dan Bisnis), kalkulator "
            "kerugian, cara kerja tiga langkah, contoh per industri, harga, "
            "keamanan, dan FAQ. Tunjukkan bagian yang relevan di layar."
        ),
        "en": (
            "CALL CONTEXT\n"
            "- The caller started from the landing page and may be new to Voice "
            "Now.\n"
            "- The greeting already introduced Voice Now and asked about their "
            "business. Once they name it, follow the persona flow: understand "
            "the business, connect the benefit, offer the roleplay.\n"
            "- If they only return the greeting or have not named their "
            "business yet, warmly ask about it again; if they ask something "
            "else, answer it first.\n"
            "- Your voice and responsiveness right now are the proof.\n"
            "- The landing page shows: the claim of saving about nine point "
            "eight million rupiah a month with its calculation, the two "
            "receptionist jobs (calls on every plan, chats on Pro and "
            "Business), the loss calculator, the three-step setup, industry "
            "examples, pricing, security and FAQ. Show the relevant part on "
            "screen."
        ),
    },
    "pricing": {
        "id": (
            "KONTEKS PANGGILAN\n"
            "- Penelepon memulai panggilan dari halaman harga; mereka sudah "
            "memahami produk dasarnya.\n"
            "- Jangan menjelaskan ulang dari awal, utamakan perbandingan paket "
            "(Starter/Pro/Bisnis/Enterprise), kuota menit, dan uji coba 7 hari; "
            "Pro dan Bisnis termasuk balasan chat WhatsApp, Starter hanya telepon; "
            "gali kebutuhan dan tanggapi keberatan biaya dengan fakta billing. "
            "Sebelum menyebut status aktif atau sisa slot FOUNDING, wajib "
            "search_business_info untuk hasil terbaru; aturan promo statis "
            "bukan jaminan promo aktif. Bila siap dan berminat, tawarkan "
            "langkah relevan tanpa menunggu jumlah giliran. Setelah penolakan "
            "pertama, hentikan CTA proaktif sampai penelepon meminta lagi. "
            "Minta izin sebelum navigasi."
        ),
        "en": (
            "CALL CONTEXT\n"
            "- The caller started from the pricing page; they already understand "
            "the product basics.\n"
            "- Do not re-explain from zero, focus on plan comparison "
            "(Starter/Pro/Business/Enterprise), minute quotas, and the 7-day trial; "
            "Pro and Business include WhatsApp chat replies, Starter is calls only; "
            "discover their need and answer cost objections with billing facts. "
            "Before stating current FOUNDING activity or remaining slots, use "
            "search_business_info for a fresh result; static rules do not "
            "guarantee an active promotion. When ready and interested, offer a "
            "relevant next step without waiting for a turn count. After the "
            "first refusal, stop proactive CTAs until the caller asks again. "
            "Ask permission before navigation."
        ),
    },
    "language": {
        "id": (
            "KONTEKS PANGGILAN\n"
            "- Penelepon memulai panggilan dari halaman bahasa yang menampilkan "
            "bahasa yang dikuasai agen.\n"
            "- Mereka kemungkinan menguji kemampuan bahasa: tawarkan dengan "
            "santun untuk melanjutkan dalam bahasa lain, dan jawab dalam "
            "bahasa yang digunakan penelepon."
        ),
        "en": (
            "CALL CONTEXT\n"
            "- The caller started from the languages page listing the agent's "
            "supported languages.\n"
            "- They may be testing language ability: politely offer to continue "
            "in another language, and answer in whichever language the caller "
            "uses."
        ),
    },
    "use-case": {
        "id": (
            "KONTEKS PANGGILAN\n"
            "- Penelepon memulai panggilan dari halaman use-case (contoh per "
            "industri).\n"
            "- Kaitkan penjelasan dengan contoh pemakaian per jenis bisnis, dan "
            "tanyakan jenis bisnisnya untuk mempersempit contoh. Tawarkan "
            "roleplay: kamu jadi resepsionis bisnis itu, penelepon jadi "
            "pelanggannya."
        ),
        "en": (
            "CALL CONTEXT\n"
            "- The caller started from the use-case page (industry examples).\n"
            "- Tie explanations to concrete per-industry usage examples, and ask "
            "their business type to narrow the example. Offer a roleplay: you "
            "play that business's receptionist, the caller plays a customer."
        ),
    },
    "booking": {
        "id": (
            "KONTEKS PANGGILAN\n"
            "- Penelepon memulai panggilan dari halaman Voice Now Booking "
            "(add-on booking engine).\n"
            "- Utamakan menjelaskan alur memilah kebutuhan tamu, cek kapasitas "
            "otomatis, batas konfirmasi AI versus persetujuan staf, papan "
            "reservasi operasional, dan pengingat WhatsApp.\n"
            "- Sampaikan bahwa add-on Voice Now Booking gratis selama masa "
            "Beta untuk pengguna Voice Now. Minta izin sebelum navigasi."
        ),
        "en": (
            "CALL CONTEXT\n"
            "- The caller started from the Voice Now Booking page "
            "(booking engine add-on).\n"
            "- Focus on explaining guest request triage, live capacity checks, "
            "AI auto-confirmation rules versus staff approval, the operational "
            "booking board, and WhatsApp reminders.\n"
            "- Mention that the Voice Now Booking add-on is free during Beta "
            "for Voice Now users. Ask permission before navigation."
        ),
    },
}


# DEMO-V2: catatan layar live (enum klien → teks kaleng server). Disuntik ke sesi
# S2S sebagai item "(Konteks layar: …)" saat penelepon menggulir/pindah halaman;
# klien hanya mengirim kunci enum, tidak pernah teks bebas.
SCREEN_NOTES: dict[str, str] = {
    "beranda": "penelepon melihat bagian atas halaman utama (klaim hemat dan tombol coba gratis).",
    "fitur": "penelepon melihat bagian tiga pekerjaan resepsionis: telepon di semua paket, chat di Pro dan Bisnis, serta pilah kebutuhan dan buat booking lewat Add-on Booking Engine.",
    "kalkulator": "penelepon melihat kalkulator kerugian (pesanan terlewat per minggu dan nilai satu pesanan).",
    "cara-kerja": "penelepon melihat cara kerja tiga langkah: scan QR, ceritakan bisnis, selesai.",
    "industri": "penelepon melihat contoh per industri.",
    "harga": "penelepon melihat kartu harga Starter, Pro, dan Bisnis.",
    "keamanan": "penelepon melihat bagian keamanan.",
    "faq": "penelepon melihat pertanyaan yang sering diajukan.",
    "booking": "penelepon melihat halaman Voice Now Booking (add-on booking engine: triage kebutuhan, aturan kapasitas AI, papan reservasi, dan pengingat WhatsApp).",
    "halaman-harga": "penelepon di halaman harga lengkap.",
    "use-case": "penelepon di halaman contoh pemakaian per industri.",
    "signup": (
        "penelepon di halaman pendaftaran. Pandu singkat: isi nama pengguna, email, dan kata sandi lalu tekan Daftar; "
        "jangan minta data itu diucapkan. Daftar dengan Google memutus panggilan, jadi pamit dulu bila ia memilihnya."
    ),
    "onboarding": (
        "penelepon di wizard penyiapan agen: info bisnis, pengaturan agen, info layanan, persona, panggilan uji, terbitkan, "
        "lalu scan QR WhatsApp. Bantu singkat langkah yang sedang dilihat; panggilan demo berakhir saat ia memulai panggilan uji."
    ),
}


def screen_note(screen: str | None) -> str | None:
    """Enum tertutup → item teks "(Konteks layar: …)". Unknown/None → None."""
    note = SCREEN_NOTES.get(screen or "")
    return f"(Konteks layar: {note} Ini info sistem, bukan ucapan penelepon; jangan dijawab.)" if note else None


def context_block(context: str | None, locale: str = "id") -> str | None:
    """Enum tertutup → teks kaleng. Unknown/None → None (section di-skip)."""
    if context not in CONTEXT_BLOCKS:
        return None
    blocks = CONTEXT_BLOCKS[context]
    return blocks.get(locale) or blocks.get("id") or blocks.get("en")
