"""PR-2 — Intent router conditional section (spec MVP §4.3).

Keyword match murah pada transcript user (TANPA LLM call — pendekatan
classifier LLM sudah pernah dicoba di spec 2026-08-25 dan dibuang karena
latensi). Section yang dirender per turn = ALWAYS_ON + section per intent.

Module daun: tidak meng-import modul `src.prompts` lain — `sections.py`
yang meng-import sini (panah satu arah, bebas import cycle).

English-first: the Indonesian keyword table is kept verbatim (Indonesian
callers must classify exactly as before) and an English table is matched as
well by default. ``detect_intent(..., locale="id")`` restricts the matcher to
the Indonesian table again.
"""

from __future__ import annotations

# Section yang selalu dirender apapun intent-nya.
# DATA_SLOTS BUKAN section — itu suffix pipeline per-call (B2B-04).
# BT-04: TUJUAN_PANGGILAN = section kondisional (render None → di-skip tanpa pin vertical).
# CTX-03: KONTEKS_PANGGILAN = section kondisional (render None → di-skip tanpa demo_context).
ALWAYS_ON: tuple[str, ...] = ("PERSONA", "KONTEKS_PANGGILAN", "TUJUAN_PANGGILAN", "ATURAN_BICARA", "BAHASA", "WAKTU")

# Fallback "default": render semua section kondisional (perilaku lama penuh).
DEFAULT_ALL: tuple[str, ...] = (
    "SITUASI", "CONTOH_DIALOG", "KONFIRMASI", "ANGKA",
    "PENAWARAN", "KEBIJAKAN", "FAQ", "TOOL",
    "LEGAL", "PEMBAYARAN",  # DEMO-KB-LEGAL: terms/privacy/refund/payment ikut default
)

# Spec §4.3 verbatim. DEMO-KB-LEGAL: policy juga merender LEGAL (terms/privasi/refund)
# dan PEMBAYARAN; "legal" intent baru untuk pertanyaan syarat/privasi murni.
_INTENT_SECTIONS: dict[str, tuple[str, ...]] = {
    "price": ("PENAWARAN", "FAQ", "KONFIRMASI", "ANGKA", "TOOL", "CONTOH_DIALOG", "PEMBAYARAN"),
    "booking": ("TOOL", "KONFIRMASI", "PENAWARAN", "CONTOH_DIALOG"),
    "policy": ("KEBIJAKAN", "LEGAL", "PEMBAYARAN", "FAQ", "TOOL"),
    "support": ("FAQ", "TOOL", "SITUASI"),
    "legal": ("LEGAL", "FAQ", "TOOL"),
    # "info" tidak punya keyword transcript — hanya bisa di-capai lewat tool hint.
    "info": ("FAQ", "KEBIJAKAN", "PENAWARAN"),
}

# Urutan = prioritas (first match wins), sesuai spec §4.3.
# FIX-TRANSCRIPT-01: "pengen/pilih/ambil" — kalimat pilihan user ("saya pengen
# private pool villa") tidak memuat keyword booking lama → jatuh ke "default"
# → semua section dirender → agen mengulang konfirmasi tiap turn (loop).
# "mau" sengaja TIDAK masuk: "mau komplain/mau batal" salah-intent (support/policy).
_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("price", ("harga", "biaya", "berapa", "tarif", "mahal", "murah", "bayar", "pembayaran", "cara bayar", "doku", "qris", "top up", "topup", "top-up")),
    # "pesan" sudah menutup memesan/pemesanan/pesanan (substring match).
    ("booking", ("pesan", "booking", "reservasi", "book", "pengen", "pilih", "ambil")),
    # "batal" menutup pembatalan. DEMO-KB-LEGAL: + refund/uang kembali keywords.
    ("policy", ("batal", "check-in", "check-out", "kebijakan", "refund", "uang kembali", "uang balik")),
    # DEMO-KB-LEGAL: intent legal untuk terms/privasi/keamanan data murni.
    ("legal", ("syarat", "ketentuan", "terms", "privasi", "privacy", "data saya", "keamanan data", "uu pdp")),
    ("support", ("masalah", "komplain", "rusak", "support", "bantuan")),
)

# English keywords for the same intents, matched by default (English is the
# default prompt language). "book"/"booking" already exist in the Indonesian
# table; the English table adds the rest without removing anything.
_KEYWORDS_EN: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("price", ("price", "cost", "how much", "fee", "expensive", "cheap", "pay", "payment", "how do i pay")),
    ("booking", ("book", "booking", "reserve", "reservation", "i'd like", "i want", "pick", "take")),
    ("policy", ("cancel", "cancellation", "check-in", "check-out", "policy", "refund", "money back")),
    ("legal", ("terms", "conditions", "privacy", "my data", "data security", "personal data")),
    ("support", ("problem", "complaint", "broken", "support", "help")),
)

# Audit gap #1: "berapa orang" (pax inquiry di tengah alur booking) mem-bias price.
# Regex \b DITOLAK — "berapa" kata utuh di frasa itu, dan \b mematahkan morfologi
# ("memesan", "harganya" — lihat komentar di _KEYWORDS). Fix: netralisasi frasa.
_PAX_PHRASES: tuple[str, ...] = ("berapa orang",)
_PAX_PHRASES_EN: tuple[str, ...] = ("how many people",)

TOOL_INTENT: dict[str, str] = {
    "create_ticket": "booking",
    "update_ticket": "booking",
    "find_tickets": "booking",  # dipakai SEBELUM update_ticket (alur booking)
    # NAT-08: dulu "price". Tapi _INTENT_SECTIONS["price"] TIDAK memuat TOOL
    # maupun CONTOH_DIALOG — jadi begitu satu pengecekan ketersediaan berhasil,
    # semua giliran berikutnya kehilangan daftar tool DAN kalimat larangan
    # mengarang ketersediaan. Kegagalan yang memperkuat dirinya sendiri.
    "check_availability": "booking",
    "search_business_info": "info",
    "navigate_browser": "info",  # redirect ke halaman marketing (harga/demo/faq)
    "fill_calculator": "info",  # DEMO-V2: kalkulator kerugian di layar demo
    "preview_ticket": "info",  # LANDING-V3-T2: contoh ringkasan roleplay di layar demo
    "escalate": "support",
}


def _keyword_tables(locale: str | None) -> tuple[tuple[tuple[str, tuple[str, ...]], ...], tuple[str, ...]]:
    """Keyword tables for a locale: ``id`` = Indonesian only, else both."""
    if locale == "id":
        return _KEYWORDS, _PAX_PHRASES
    en_words = dict(_KEYWORDS_EN)
    # Same intent priority as the Indonesian table; each intent gets the union
    # of its Indonesian and English keywords.
    merged = tuple((intent, words + en_words.get(intent, ())) for intent, words in _KEYWORDS)
    return merged, _PAX_PHRASES + _PAX_PHRASES_EN


def detect_intent(transcript: str, tool_hint: str | None = None, locale: str = "en") -> str:
    """Intent untuk turn ini: tool hint OVERRIDE, keyword transcript fallback.

    Spec §4.3 menempatkan tool hint SETELAH deteksi keyword — artinya hint
    dari tool call terakhir menimpa hasil keyword ("berapa harga" + baru saja
    escalate → tetap support). Tool yang tak dikenal → jatuh ke keyword.

    ``locale`` selects the keyword tables: default ``en`` matches Indonesian
    and English (English-first, Indonesian callers unaffected); ``id`` matches
    the Indonesian table only, which is the pre-locale behaviour.

    # ponytail: phrase-guard `_PAX_PHRASES` + hint TTL 2 turn (session_state) sudah dipasang (audit gap #1).
    """
    if tool_hint:
        mapped = TOOL_INTENT.get(tool_hint)
        if mapped:
            return mapped
    keywords, pax_phrases = _keyword_tables(locale)
    text = (transcript or "").casefold()
    for phrase in pax_phrases:
        if phrase in text:
            text = text.replace(phrase, " ")
    for intent, words in keywords:
        if any(w in text for w in words):
            return intent
    return "default"


def select_sections(intent: str) -> tuple[str, ...]:
    """ALWAYS_ON + section intent. Intent tak dikenal → semua (fallback aman)."""
    conditional = _INTENT_SECTIONS.get(intent, DEFAULT_ALL)
    return ALWAYS_ON + conditional


if __name__ == "__main__":
    # Selftest: kasus kunci spec §4.9 (10 pola keyword dipadatkan).
    assert detect_intent("Berapa harga villa private pool?") == "price"
    assert detect_intent("mau booking tanggal besok") == "booking"
    assert detect_intent("kalau batal bisa refund tidak?") == "policy"
    assert detect_intent("ada masalah di kamar, ac rusak") == "support"
    assert detect_intent("halo") == "default"
    assert detect_intent("", tool_hint="create_ticket") == "booking"
    assert detect_intent("halo", tool_hint="search_business_info") == "info"
    assert detect_intent("berapa harga", tool_hint="escalate") == "support"  # hint override
    assert detect_intent("mau pesan", tool_hint="check_availability") == "booking"
    assert detect_intent("oke kalau saya pengen private pool villa") == "booking"  # FIX-TRANSCRIPT-01
    # First-match-wins pada transcript campur.
    assert detect_intent("harga booking") == "price"
    assert detect_intent("berapa orang") == "default"
    assert detect_intent("berapa orang dan berapa harga villa") == "price"
    assert detect_intent("mau pesan, berapa orang ya?") == "booking"
    # DEMO-KB-LEGAL: intent legal + keyword pembayaran.
    assert detect_intent("syarat dan ketentuannya bagaimana?") == "legal"
    assert detect_intent("apakah data saya aman?") == "legal"
    assert detect_intent("cara bayarnya gimana?") == "price"
    assert detect_intent("bisa top up tidak?") == "price"
    # English-first: English callers classify by default, Indonesian still does.
    assert detect_intent("how much is a room?") == "price"
    assert detect_intent("I want to book a table") == "booking"
    assert detect_intent("can I cancel?") == "policy"
    assert detect_intent("what are your terms and conditions?") == "legal"
    assert detect_intent("there is a problem in my room") == "support"
    assert detect_intent("how many people") == "default"
    assert detect_intent("how many people and how much is it?") == "price"
    # locale="id" = Indonesian keywords only (pre-locale behaviour).
    assert detect_intent("how much is a room?", locale="id") == "default"
    assert detect_intent("berapa harga villa?", locale="id") == "price"
    for intent in (*_INTENT_SECTIONS, "default"):
        sel = select_sections(intent)
        assert all(s in sel for s in ALWAYS_ON), (intent, sel)
    assert select_sections("tidak_ada") == ALWAYS_ON + DEFAULT_ALL
    print(f"[prompts.intent_router] OK ({len(_KEYWORDS)} intent ber-keyword (id) / "
          f"{len(_KEYWORDS_EN)} (en), "
          f"{len(TOOL_INTENT)} tool dipetakan)")
