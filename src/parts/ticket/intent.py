"""Ticket engine — HUM-03 deterministic caller-intent keyword detector.

Part of the :mod:`src.ticket` split; the facade re-exports every name here.
"""
from __future__ import annotations

import re


# ---------------------------------------------------------------------------
# HUM-03 lapis 3 — detektor NIAT PERMINTAAN deterministik per vertikal
# ---------------------------------------------------------------------------
# Sumber: playbook §6.3 sprint "WA Natural" (kolom "Jenis permintaan di telepon").
# Sengaja HANYA bentuk permintaan — pertanyaan info murni (menu/harga/jam/lokasi/
# fasilitas) TIDAK boleh memicu tiket ("penelepon info saja jangan disodori
# reservasi"). Dipakai jaring akhir panggilan (src/pipeline/core.py `stop()`).
_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "restaurant": (
        "reservasi", "reservation", "booking", "book a table", "book table",
        "pesan meja", "pesan tempat", "meja untuk", "table for",
        "rombongan", "group booking", "acara", "event", "ulang tahun",
        "takeaway", "take away", "bungkus", "dibungkus", "mau pesan", "pesan makanan",
        "order makanan", "mau order", "mau delivery", "delivery ke", "antar ke", "kirim ke",
        "bisa delivery", "bisa antar", "bisa kirim", "catering",
    ),
    "villa": (
        "reservasi", "reservation", "booking", "book", "pesan kamar", "pesan villa",
        "mau inap", "menginap", "inap", "sewa villa", "sewa kamar", "stay",
        "check in", "check-in", "cekin", "kamar untuk", "room for", "room booking",
        "nights", "malam menginap", "antar jemput", "jemput bandara", "airport pickup",
    ),
    "clinic": (
        "janji", "janji temu", "appointment", "periksa", "pemeriksaan", "treatment",
        "terapis", "therapist", "dokter", "jadwal dokter", "booking", "reservasi",
        "mau konsultasi", "konsultasi", "spa", "massage", "pijat", "buat jadwal", "atur jadwal",
    ),
    "retail": (
        "pesanan", "pesan barang", "pesan satu", "mau pesan", "mau order", "order barang",
        "beli", "pembelian", "retur", "tukar barang", "penukaran", "komplain", "keluhan",
        "minta dikirim", "kirim barang", "kirim ke", "delivery ke",
    ),
    "properti": (
        "survei", "survey", "viewing", "lihat unit", "mau lihat", "kunjungan",
        "jadwal kunjungan", "atur kunjungan", "unit", "rumah", "apartemen", "ruko",
        "mau sewa", "mau beli", "inspection",
    ),
    "logistik": (
        "resi", "nomor resi", "kiriman", "paket", "lacak", "tracking", "track",
        "cek paket", "cek kiriman", "telat", "terlambat", "rusak", "hilang",
        "ubah alamat", "ganti alamat", "komplain", "keluhan", "pickup", "jemput paket",
        "mau kirim", "kirim paket",
    ),
    "sales_meeting": (
        "meeting", "demo", "presentasi", "jadwal meeting", "atur meeting", "mau diskusi",
        "diskusi", "konsultasi produk", "appointment", "schedule a call", "bicara dengan sales",
    ),
    "voice_now": (
        "meeting", "demo", "presentasi", "mau diskusi", "diskusi", "konsultasi produk",
        "schedule a call", "bicara dengan sales", "berlangganan", "langganan",
    ),
}
# Berlaku untuk SEMUA vertikal (permintaan generik yang tak bergantung jenis bisnis).
_GENERIC_INTENT: tuple[str, ...] = (
    "minta dihubungi", "bisa dihubungi", "hubungi kembali", "hubungi saya", "dihubungi",
    "ditelepon", "telepon kembali", "telepon saya", "call me back", "get back to me",
    "bicara dengan staf", "bicara dengan tim", "minta sambung", "minta bicara",
    "titip pesan", "titip", "keluhan", "komplain", "permintaan", "complain",
    # Handset UAT 21 Okt: "pesanan salah, kecewa" lolos tanpa tiket — keluhan tanpa
    # kata "komplain/keluhan" tetap untuk ditindaklanjuti staf. "salah" sendirian
    # sengaja tidak masuk ("salah sambung" bukan keluhan).
    "kecewa", "mengecewakan", "pesanan salah", "pesanannya salah", "pesanan saya salah",
    "salah pesanan", "salah kirim", "complaint", "disappointed", "wrong order",
)

_INTENT_RE: dict[str, re.Pattern] = {
    v: re.compile(r"\b(?:" + "|".join(re.escape(k) for k in kws) + r")\b")
    for v, kws in _INTENT_KEYWORDS.items()
}
_GENERIC_INTENT_RE = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in _GENERIC_INTENT) + r")\b")

# Explicit requests for a human must survive the information-question filter
# (e.g. "Apakah saya bisa bicara dengan manusia?"). Keep this narrow: a
# general question about whether staff are human is not a request to hand off.
_HUMAN_REQUEST_RE = re.compile(
    r"\b(?:ingin|mau|boleh|bisa|minta|pengen)\s+(?:berbicara|bicara|ngobrol|"
    r"terhubung|disambung)(?:\s+(?:dengan|ke|sama))?\s+(?:staf|petugas|tim|manusia|orang)\b"
    r"|\b(?:want to|need to|would like to|can i|could i|may i)\s+(?:speak|talk)\s+"
    r"(?:to|with)\s+(?:(?:a|an|the)\s+)?(?:human|person|staff|agent)\b"
)
_HUMAN_NEGATION_RE = re.compile(r"\b(?:tidak|tak|bukan|jangan|nggak|enggan|not|never|don't|dont)\b")

# HUM-08R (bukti putaran-4, clinic_02): "harga pijat Bali berapa?" kena kata
# kunci vertikal "pijat" → lapis 3 menicket PERTANYAAN info. Pertanyaan info
# murni (harga/jam/lokasi/menu) dijawab, bukan dicatat (§6.2) — kecuali ada
# kata kerja tindakan di kalimat yang sama ("pesan pijat", "booking massage").
_INFO_QUESTION_RE = re.compile(
    r"\b(berapa|apakah|jam buka|buka jam|sampai jam|tutup hari|di ?mana|"
    r"lokasi|alamat|apa saja|ada nggak|ada tidak|how much|what time|"
    r"where is|where are|do you (?:have|serve)|is there|are there)\b"
)
_INFO_QUESTION_EXEMPT_RE = re.compile(
    r"\b(reservasi|reservation|booking|book\s|pesan|order|atur|buat janji|"
    r"buat jadwal|janji|appointment|inap|menginap|kirim|delivery|antar|"
    r"retur|tukar|komplain|keluhan|survei|survey|kunjungan|lihat unit|"
    r"hubungi|dihubungi|titip|jemput|kecewa|mengecewakan|pesanan(?:nya| saya)? salah|"
    r"salah (?:pesanan|kirim)|complaint|disappointed|wrong order)\b"
)


def detect_caller_intent(text: str, vertical: str | None = None) -> str | None:
    """Kata kunci niat permintaan yang cocok di satu giliran penelepon (None bila info murni).

    `vertical` tak dikenal/None → semua tabel vertikal ikut dipindai (jalur demo /
    panggilan tanpa pin). Return kata kunci pemicu — dipakai untuk ringkasan
    deterministik & telemetri, bukan untuk keputusan bisnis lain.
    """
    low = (text or "").casefold()
    if not low.strip():
        return None
    human = _HUMAN_REQUEST_RE.search(low)
    if human and not _HUMAN_NEGATION_RE.search(low[:human.start()]):
        return human.group(0)
    if human:
        return None
    if _INFO_QUESTION_RE.search(low) and not _INFO_QUESTION_EXEMPT_RE.search(low):
        return None  # pertanyaan info murni — dijawab, bukan dicatat (HUM-08R)
    pats = [_INTENT_RE[vertical]] if vertical in _INTENT_RE else list(_INTENT_RE.values())
    pats.append(_GENERIC_INTENT_RE)
    for pat in pats:
        m = pat.search(low)
        if m:
            return m.group(0)
    return None
