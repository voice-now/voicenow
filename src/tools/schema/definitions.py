"""Tool definitions (OpenAI-compatible) and their shared slot arguments.

Part of :mod:`src.tools.schema`; see its package docstring.
"""
from __future__ import annotations

from src.tools.browser import NAVIGATE_TARGETS


_VERTICAL_ARG = {
    "vertical": {
        "type": "string",
        "description": "Vertikal bisnis: 'villa' (default), 'restaurant', 'sales_meeting', 'clinic'.",
        "enum": ["villa", "restaurant", "sales_meeting", "clinic", "voice_now",
                 "retail", "properti", "logistik"],
    },
}

_SLOT_ARGS = {
    "nama": {"type": "string", "description": "Nama pemesan/pasien/caller."},
    "tanggal": {"type": "string", "description": "Tanggal APA ADANYA dari ucapan caller."},
    "pax": {"type": "integer", "description": "Jumlah orang/pasien."},
    "malam": {"type": "integer", "description": "Jumlah malam menginap (villa)."},
    "jam": {"type": "string", "description": "Jam kedatangan, mis. '19.00' (restaurant/clinic)."},
    "dokter": {"type": "string", "description": "Nama dokter (clinic)."},
    "keluhan": {"type": "string", "description": "Keluhan pasien (clinic)."},
    "area": {"type": "string", "description": "Area meja: indoor / outdoor / bar (restaurant)."},
    "room_pref": {"type": "string", "description": "Preferensi kamar (villa)."},
    "catatan": {"type": "string", "description": "Catatan tambahan."},
    # BT-01: slot vertical baru (retail/properti/logistik).
    "kebutuhan": {"type": "string", "description": "Kebutuhan/permintaan caller (retail/logistik), mis. 'tukar barang', 'keluhan kiriman'."},
    "resi": {"type": "string", "description": "Nomor resi kiriman (logistik)."},
    "minat": {"type": "string", "description": "Unit/produk yang diminati (properti)."},
}


def _schema(
    name: str, description: str, required: list[str], extra: dict | None = None, optional_slots: tuple[str, ...] = ()
) -> dict:
    # Slot lintas vertikal sengaja DIPERTAHANKAN (dokter di check_availability/create_ticket dll. —
    # enum vertical adalah guard-nya; prune hanya tool non-slot-filling).
    props = {k: _SLOT_ARGS[k] for k in required if k in _SLOT_ARGS}
    props.update({k: _SLOT_ARGS[k] for k in optional_slots if k in _SLOT_ARGS})
    props.update(_VERTICAL_ARG)
    props.update(extra or {})
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
        },
    }

TOOLS_SCHEMA: list[dict] = [
    _schema(
        "check_availability",
        # NR-16: tenant tak lagi ditawari tool ini (profil); tinggal jalur demo/eval tanpa pin.
        "Cek ketersediaan untuk tanggal & jumlah orang (kamar/meja). Bukan untuk pertanyaan harga — itu search_business_info. Tanggal apa adanya + pax integer.",
        ["tanggal", "pax"],
        optional_slots=("jam", "malam", "dokter", "area", "room_pref"),
    ),
    _schema(
        "find_tickets",
        "Cari tiket/reservasi lama by nama/tanggal (maks 5). Pakai SEBELUM update_ticket jika caller tidak tahu id-nya. JANGAN panggil untuk booking baru — itu create_ticket. Output: daftar tiket + id.",
        [],
        optional_slots=("nama", "tanggal"),
    ),
    # NR-16 (owner 7 Okt) + HUM-04 (capture-only v2): agen bukan CRM — tak punya
    # data meja/kamar/jadwal, jadi permintaan dicatat apa adanya & diteruskan ke
    # tim. Deskripsi tool selaras section PERMINTAAN: boleh SATU pertanyaan
    # lanjutan lebih dulu, apa pun jawabannya tetap dicatat.
    {
        "type": "function",
        "function": {
            "name": "create_ticket",
            "description": "Catat permintaan penelepon untuk diteruskan ke tim (reservasi/booking, janji temu, meeting, pesanan, keluhan, minta dihubungi). JANGAN mengecek atau menjanjikan ketersediaan. Isi apa yang sudah ia sebut; untuk detail yang belum disebut ikuti aturan permintaan di prompt — apa pun jawabannya, tetap panggil tool ini. Detail susulan → panggil lagi.",
            "parameters": {
                "type": "object",
                "properties": {
                    "kebutuhan": {"type": "string", "description": "Ringkasan permintaan dengan kata-kata penelepon, HANYA detail yang benar-benar ia sebut — mis. 'reservasi meja <tanggal> <jam> untuk <jumlah> orang' (LF-099: contoh berisi nilai nyata dulu ikut disebut agen sebagai fakta)."},
                    "nama": {"type": "string", "description": "Nama penelepon — hanya bila ia menyebutnya."},
                    "tanggal": {"type": "string", "description": "Tanggal persis seperti diucapkan, mis. 'besok', 'tanggal sepuluh'."},
                    "jam": {"type": "string", "description": "Jam persis seperti diucapkan."},
                    "pax": {"type": "integer", "description": "Jumlah orang — hanya bila disebut."},
                    "catatan": {"type": "string", "description": "Detail lain yang disebut penelepon."},
                },
                "required": ["kebutuhan"],
                "additionalProperties": False,
            },
        },
    },
    _schema(
        "update_ticket",
        "Ubah tiket by id (dari find_tickets). Hanya field dengan writable=true di profile yang boleh diubah.",
        ["id"],
        {"id": {"type": "integer", "description": "ID tiket dari find_tickets."}},
        optional_slots=("tanggal", "pax", "jam", "catatan"),
    ),
    _schema(
        "escalate",
        "Catat agar staf menghubungi penelepon kembali (panggilan tidak diputus). HANYA bila penelepon minta bicara dengan staf atau setuju dihubungi staf.",
        ["reason"],
        {"reason": {"type": "string", "description": "Alasan eskalasi."},
         "summary": {"type": "string", "description": "Ringkasan AI 1-2 kalimat utk staf callback (opsional)."}},
        optional_slots=(),
    ),
    {
        "type": "function",
        "function": {
            "name": "search_business_info",
            "description": "Cari informasi spesifik di knowledge base (menu, harga, kebijakan, FAQ). Pakai untuk 'berapa harga', 'apa itu ...', 'ada menu apa', 'kebijakan batal'. JANGAN panggil untuk info yang sudah tertulis di prompt ini (jam buka, layanan utama, apa pun yang sudah tertera). Bukan untuk mencatat permintaan reservasi/booking. Pertanyaan berisi beberapa topik → panggil sekali PER TOPIK dalam giliran yang sama. Param query 2–6 kata kunci, pakai nama item persis seperti diucapkan penelepon (bahasa apa pun).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "2–6 kata kunci; nama item persis seperti diucapkan penelepon."},
                    "top_k": {"type": "integer", "description": "Maks hasil (default 5)."},
                    "max_chars": {"type": "integer", "description": "Cap total respons (default 3200)."},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate_browser",
            # DEMO-V2: tujuan enum (server memetakan ke halaman/bagian); izin bertingkat ada di prompt demo.
            "description": "Show a part of the Voice Now site on the caller's screen: scroll to and highlight a section on the same page, or open another page. Scrolling/highlighting only needs to be announced; offer briefly before changing page.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string", "enum": list(NAVIGATE_TARGETS),
                               "description": "Destination section/page. On the landing page prefer its own sections: fitur (calls and chat), kalkulator, cara-kerja, industri, keamanan, faq. Other pages only when needed: booking, bahasa, use-case-<industry>, bantuan (support), keamanan-detail, privasi, syarat, refund."},
                    "reason": {"type": "string", "description": "Alasan singkat."},
                },
                "required": ["target", "reason"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fill_calculator",
            "description": "Fill the loss calculator on the caller's screen with their own numbers and get the estimated monthly loss to say aloud. Use it only after the caller states missed orders per week and the value of one order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "orders_per_week": {"type": "integer", "minimum": 1, "maximum": 30, "description": "Orders or customers missed per week."},
                    "order_value": {"type": "integer", "minimum": 100000, "maximum": 5000000, "description": "Value of one order in rupiah."},
                },
                "required": ["orders_per_week", "order_value"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_ticket",
            # LANDING-V3-T2: demo publik saja; tidak menyimpan tiket.
            "description": "Saat roleplay (kamu resepsionis bisnis penelepon, ia pelanggannya), tampilkan di layar penelepon contoh ringkasan permintaan yang masuk ke dashboard timnya. Panggil sekali setelah penelepon menyebut permintaan dan detail utamanya. Hanya tampilan: tidak menyimpan apa pun dan bukan konfirmasi ketersediaan.",
            "parameters": {
                "type": "object",
                "properties": {
                    "request": {"type": "string", "description": "Jenis permintaan singkat, mis. Booking meja, Reservasi kamar, Janji temu."},
                    "business_name": {"type": "string", "description": "Nama bisnis dalam roleplay, bila disebut."},
                    "customer_name": {"type": "string", "description": "Nama pelanggan dalam roleplay, bila disebut."},
                    "when": {"type": "string", "description": "Hari, tanggal, atau jam seperti diucapkan, bila disebut."},
                    "party_size": {"type": "integer", "minimum": 1, "maximum": 500, "description": "Jumlah orang, bila disebut."},
                    "notes": {"type": "string", "description": "Catatan lain dari pelanggan, bila ada."},
                },
                "required": ["request"],
                "additionalProperties": False,
            },
        },
    },
]
