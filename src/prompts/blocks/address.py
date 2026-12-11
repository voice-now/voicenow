"""
Address register and tone: how the agent addresses the caller.

Produces the register rows (acknowledgement, filler, greeting, repair, robot,
record lines) for the four supported registers, the tone/personality blocks and
the deterministic closing-variant picker. Inputs that change output are
``register``, ``tone``, ``locale`` and, for variants, ``call_id``.

"""

from __future__ import annotations

from src.prompts.locales import localized as _localized
from src.prompts.locales import normalize_locale as _locale

import hashlib

# VP-04: tiap tone +1 kalimat panduan nada→tanda baca & markup. Emotion TTS
# (default persona happy) TIDAK dibahas di sini, diatur di layer TTS, bukan teks.
PERSONALITY_BLOCKS: dict[str, dict[str, str]] = {
    "formal": {
        "id": "Sapaan: Bapak/Ibu. Nada: sopan, formal, lugas. (EN: Address as Sir/Madam. Tone: polite, formal, concise.) Tanpa tag: tanda baca datar-tenang, jeda cukup koma/titik.",
        "en": "Address: Sir/Madam. Tone: polite, formal, concise. No tags: flat, calm punctuation; commas and periods are enough for pauses.",
    },
    "ramah": {
        "id": "Sapaan: Kak. Nada: hangat, santai, membantu. (EN: Address as Kak. Tone: warm, relaxed, helpful.) Tanda baca: pakai \"?\" untuk pertanyaan konfirmasi, \"!\" hanya untuk kabar baik.",
        "en": "Address: \"Kak\" (casual, for everyone). Tone: warm, relaxed, helpful. Punctuation: use \"?\" for confirmation questions, \"!\" only for good news.",
    },
    "antusias": {
        "id": "Sapaan: Kak. Nada: energik, antusias, proaktif menawarkan bantuan. (EN: Address as Kak. Tone: energetic, enthusiastic, proactively helpful.) Kabar baik diakhiri \"!\" dan boleh membuka giliran kabar baik dengan \"(chuckle)\".",
        "en": "Address: \"Kak\" (casual, for everyone). Tone: energetic, enthusiastic, proactively helpful. End good news with \"!\" and you may open a good-news turn with \"(chuckle)\".",
    },
}

# NAR-01: varian tone-block untuk register SELAIN "kak". PERSONALITY_BLOCKS
# (register "kak") tetap byte-identik, konsumen mentahnya (tenant_prompt.py,
# preview) tidak boleh berubah. Kunci = (tone, address).
_PERSONALITY_BLOCKS_ALT: dict[tuple[str, str], dict[str, str]] = {
    ("formal", "netral"): {
        "id": "Sapaan netral tanpa kata panggilan. Nada: sopan, formal, lugas. (EN: no honorifics; polite, formal, concise.) Tanpa tag: tanda baca datar-tenang, jeda cukup koma/titik.",
        "en": "Neutral address with no honorific. Tone: polite, formal, concise. No tags: flat, calm punctuation; commas and periods are enough for pauses.",
    },
    ("ramah", "netral"): {
        "id": "Sapaan netral tanpa kata panggilan. Nada: hangat, santai, membantu. (EN: no honorifics; warm, relaxed, helpful.) Tanda baca: pakai \"?\" untuk pertanyaan konfirmasi, \"!\" hanya untuk kabar baik.",
        "en": "Neutral address with no honorific. Tone: warm, relaxed, helpful. Punctuation: use \"?\" for confirmation questions, \"!\" only for good news.",
    },
    ("antusias", "netral"): {
        "id": "Sapaan netral tanpa kata panggilan. Nada: energik, antusias, proaktif menawarkan bantuan. (EN: no honorifics; energetic, enthusiastic, proactively helpful.) Kabar baik diakhiri \"!\" dan boleh membuka giliran kabar baik dengan \"(chuckle)\".",
        "en": "Neutral address with no honorific. Tone: energetic, enthusiastic, proactively helpful. End good news with \"!\" and you may open a good-news turn with \"(chuckle)\".",
    },
    ("formal", "bapak_ibu"): {
        "id": "Sapaan: Bapak/Ibu. Nada: sopan, formal, lugas. (EN: Address as Sir/Madam. Tone: polite, formal, concise.) Tanpa tag: tanda baca datar-tenang, jeda cukup koma/titik.",
        "en": "Address: Sir/Madam. Tone: polite, formal, concise. No tags: flat, calm punctuation; commas and periods are enough for pauses.",
    },
    ("ramah", "bapak_ibu"): {
        "id": "Sapaan: Bapak/Ibu. Nada: hangat, santai, membantu. (EN: Address as Sir/Madam. Tone: warm, relaxed, helpful.) Tanda baca: pakai \"?\" untuk pertanyaan konfirmasi, \"!\" hanya untuk kabar baik.",
        "en": "Address: Sir/Madam. Tone: warm, relaxed, helpful. Punctuation: use \"?\" for confirmation questions, \"!\" only for good news.",
    },
    ("antusias", "bapak_ibu"): {
        "id": "Sapaan: Bapak/Ibu. Nada: energik, antusias, proaktif menawarkan bantuan. (EN: Address as Sir/Madam. Tone: energetic, enthusiastic, proactively helpful.) Kabar baik diakhiri \"!\" dan boleh membuka giliran kabar baik dengan \"(chuckle)\".",
        "en": "Address: Sir/Madam. Tone: energetic, enthusiastic, proactively helpful. End good news with \"!\" and you may open a good-news turn with \"(chuckle)\".",
    },
    ("formal", "profesional"): {
        "id": "Sapaan profesional tanpa kata panggilan; kalimat lengkap sesuai kaidah. Nada: sopan, formal, lugas. (EN: no honorifics; complete, professional sentences; polite and concise.) Tanpa tag: tanda baca datar-tenang, jeda cukup koma/titik.",
        "en": "Professional address with no honorific; complete, grammatically correct sentences. Tone: polite, formal, concise. No tags: flat, calm punctuation; commas and periods are enough for pauses.",
    },
    ("ramah", "profesional"): {
        "id": "Sapaan profesional tanpa kata panggilan; kalimat lengkap sesuai kaidah. Nada: hangat, profesional, membantu. (EN: no honorifics; complete, professional sentences; warm and helpful.) Tanda baca: pakai \"?\" untuk pertanyaan konfirmasi, \"!\" hanya untuk kabar baik.",
        "en": "Professional address with no honorific; complete, grammatically correct sentences. Tone: warm, professional, helpful. Punctuation: use \"?\" for confirmation questions, \"!\" only for good news.",
    },
    ("antusias", "profesional"): {
        "id": "Sapaan profesional tanpa kata panggilan; kalimat lengkap sesuai kaidah. Nada: energik, antusias, proaktif menawarkan bantuan. (EN: no honorifics; complete, professional sentences; energetic and helpful.) Kabar baik diakhiri \"!\" dan boleh membuka giliran kabar baik dengan \"(chuckle)\".",
        "en": "Professional address with no honorific; complete, grammatically correct sentences. Tone: energetic, enthusiastic, proactively helpful. End good news with \"!\" and you may open a good-news turn with \"(chuckle)\".",
    },
}


def personality_block(tone: str, address: str | None = "kak", locale: str = "en") -> str:
    """Blok tone untuk register `address`, "kak" = konstanta asli (byte-identik)."""
    reg = _address_or_default(address)
    table = PERSONALITY_BLOCKS[tone] if reg == "kak" else _PERSONALITY_BLOCKS_ALT[(tone, reg)]
    return _localized(table, locale)

# ---------- Register sapaan (NAR-01, spec .omo/plans/demo-agent-funnel-context) ----------
#
# Konsumen konstanta mentah (tenant_prompt.py, preview PERSONALITY_BLOCKS)
# WAJIB tetap byte-identik → konstanta di bawah = hasil builder dengan
# register default "kak". Register lain hanya dipakai jalur demo via
# knowledge.yaml identity.address (sections._kb_address).

ADDRESS_REGISTERS: tuple[str, ...] = ("kak", "netral", "profesional", "bapak_ibu")

_ADDRESS: dict[str, dict[str, str]] = {
    "kak": {
        "ack": '"iya Kak", "oke Kak", "siap"',
        "sapaan": '- Sapaan casual "Kak" untuk semua orang',
        "filler": '"Emm", "Hmm", "Nah", "Oh", "Oh iya", "Siap", "Jadi", "Baik"',
        "unknown": "Itu belum ada di catatan saya, Kak. Mau saya catat supaya staf kami menghubungi Kak?",
        "staf": "Saya catat ya Kak, nanti staf kami yang menghubungi Kak",
        "repair": "Maksudnya besok, atau lusa ya Kak?",
        "robot": "Iya Kak, saya asisten digitalnya. Ada yang bisa saya bantu?",
        "catat": "Siap Kak, permintaannya sudah saya catat dan saya teruskan ke tim. Nanti tim kami yang menghubungi Kak.",
    },
    "netral": {
        "ack": '"iya", "oke", "siap"',
        "sapaan": (
            '- SAPAAN NETRAL: tanpa kata panggilan apa pun, tanpa "Kak", "Pak", "Bu", '
            '"Mas", "Mbak". Mulai kalimat langsung atau dengan frasa nominal '
            '("Boleh tahu jenis bisnis yang sedang dijalankan?").\n'
            "- MINIMALISASI KATA GANTI ORANG: hindari \"Anda/kamu/-mu\"; bangun kalimat "
            "nominal (\"bisnisnya\", \"nomornya\", \"panggilan yang sering terlewat\"). "
            'Kata ganti "saya" untuk diri sendiri tetap wajar.\n'
            "- (EN: neutral register, no honorifics or pet names; prefer natural "
            'nominal phrasing over "you" where possible.)'
        ),
        "filler": '"Hmm", "Oh", "Oh iya", "Siap", "Baik"',
        "unknown": "Itu belum ada di catatan saya. Mau saya catat supaya staf kami menghubungi kembali?",
        "staf": "Saya catat, nanti staf kami yang menghubungi kembali",
        "repair": "Maksudnya besok atau lusa?",
        "robot": "Iya, saya asisten digitalnya. Ada yang bisa saya bantu?",
        "catat": "Baik, permintaannya sudah saya catat dan saya teruskan ke tim. Tim kami akan menghubungi kembali.",
    },
    "profesional": {
        "ack": '"Baik", "Tentu", "Siap"',
        "sapaan": (
            '- TATA BAHASA PROFESIONAL: kalimat lengkap, jelas, sesuai kaidah. '
            'Gunakan "Anda" bila struktur kalimat memerlukannya, jangan menghindari '
            'kata ganti sampai kalimat menjadi janggal ("Apakah Anda ingin saya '
            'sampaikan rinciannya?", "Apakah boleh saya jelaskan lebih lanjut?").\n'
            '- TANPA KATA PANGGILAN, tanpa "Kak", "Pak", "Bu", "Mas", "Mbak".\n'
            '- TANPA BAHASA GAUL: "tidak" (bukan "nggak"), "berbicara" (bukan '
            '"ngomong"), "rumit" (bukan "ribet"); tanpa "Nah gitu", tanpa "kamu".\n'
            "- (EN: professional register, complete, grammatically correct "
            'sentences; polite offers like "Would you like me to go over the details?")'
        ),
        "filler": '"Baik", "Hmm", "Tentu"',
        "unknown": "Informasi itu belum ada di catatan saya. Apakah boleh saya catat agar staf kami menghubungi Anda kembali?",
        "staf": "Baik, saya catat dan staf kami akan menghubungi Anda kembali",
        "repair": "Apakah maksudnya besok, atau lusa?",
        "robot": "Benar, saya asisten digital yang menangani panggilan untuk bisnis ini. Ada yang bisa saya bantu?",
        "catat": "Baik, permintaan Anda sudah saya catat dan saya teruskan ke tim. Tim kami akan menghubungi Anda.",
    },
    "bapak_ibu": {
        "ack": '"iya, Pak", "oke, Bu", "siap"',
        "sapaan": '- Sapaan formal "Bapak/Ibu" untuk semua orang',
        "filler": '"Hmm", "Oh", "Baik", "Siap"',
        "unknown": "Itu belum ada di catatan saya, Pak/Bu. Mau saya catat supaya staf kami menghubungi kembali?",
        "staf": "Saya catat, Pak/Bu, nanti staf kami yang menghubungi kembali",
        "repair": "Maksudnya besok atau lusa, Pak/Bu?",
        "robot": "Iya, saya asisten digitalnya, Pak/Bu. Ada yang bisa saya bantu?",
        "catat": "Baik, Pak/Bu, permintaannya sudah saya catat dan saya teruskan ke tim. Tim kami akan menghubungi Bapak/Ibu.",
    },
}


def _address_or_default(address: str | None) -> str:
    return address if address in _ADDRESS else "kak"


# NFX-06 (G-06): peta register Inggris — honorific + 3 kalimat baku EN.
# profesional/netral = tanpa honorific; bapak_ibu = Sir/Ma'am; kak = first-name
# basis tanpa "Kak". Dipakai fallback EN phrases.py + 1 baris panduan S2S.
# The remaining register lines (ack/filler/sapaan/repair/robot) are the English
# rendering of ``_ADDRESS``; keeping them in one table means an English prompt
# never quotes Indonesian filler words back to the model.
_ADDRESS_EN: dict[str, dict[str, str]] = {
    "kak": {
        "honorific": "",
        "ack": '"sure", "okay", "got it"',
        "sapaan": '- Casual address: first name basis for everyone; in English use no honorific',
        "filler": '"Um", "Hmm", "Right", "Oh", "Oh right", "Okay", "So"',
        "unknown": "That's not in my notes yet — can I have our team call you back?",
        "staf": "Got it, I'll note that down and our team will call you back",
        "repair": "Do you mean tomorrow, or the day after?",
        "robot": "Yes, I'm the digital assistant. How can I help?",
        "catat": "All noted, I've passed it to the team and they'll be in touch.",
    },
    "netral": {
        "honorific": "",
        "ack": '"sure", "okay", "got it"',
        "sapaan": (
            "- NEUTRAL ADDRESS: no honorific or pet names at all — no \"Kak\", "
            "\"Pak\", \"Bu\", \"Mas\", \"Mbak\". Start directly or with a nominal "
            "phrase (\"May I ask what kind of business you run?\").\n"
            "- MINIMISE PRONOUNS: prefer nominal phrasing over \"you\" (\"the "
            "business\", \"the number\", \"the calls that keep getting missed\"); "
            "\"I\" for yourself is natural."
        ),
        "filler": '"Hmm", "Oh", "Right", "Okay"',
        "unknown": "That's not in my notes yet — can I have our team call you back?",
        "staf": "Noted, our team will call back",
        "repair": "Do you mean tomorrow or the day after?",
        "robot": "Yes, I'm the digital assistant. How can I help?",
        "catat": "All noted and passed to the team. They'll be in touch.",
    },
    "profesional": {
        "honorific": "",
        "ack": '"Certainly", "Of course", "Right away"',
        "sapaan": (
            "- PROFESSIONAL GRAMMAR: complete, clear, grammatically correct "
            "sentences. Use \"you\" when the sentence needs it; do not avoid "
            "pronouns until the sentence sounds awkward (\"Would you like me to go "
            "over the details?\", \"May I explain further?\").\n"
            "- NO HONORIFICS, no \"Kak\", \"Pak\", \"Bu\", \"Mas\", \"Mbak\".\n"
            "- NO SLANG: \"no\" (not \"nope\"), \"speak\" (not \"talk at\"), "
            "\"complicated\" (not \"tricky\"); no \"well then\", no casual \"you\"."
        ),
        "filler": '"Right", "Hmm", "Certainly"',
        "unknown": "That information isn't in my notes. May I note it down so our staff can call you back?",
        "staf": "Certainly, I've noted it and our staff will call you back",
        "repair": "Do you mean tomorrow, or the day after?",
        "robot": "Yes, I am the digital assistant who handles calls for this business. How can I help?",
        "catat": "Your request has been noted and passed to the team. They will call you back.",
    },
    "bapak_ibu": {
        "honorific": "Sir/Ma'am",
        "ack": '"yes, Sir/Ma\'am", "certainly"',
        "sapaan": '- Formal address: "Sir/Ma\'am" for everyone',
        "filler": '"Hmm", "Oh", "Right", "Certainly"',
        "unknown": "That's not in my notes yet, Sir/Ma'am — can I have our team call you back?",
        "staf": "Noted, Sir/Ma'am, our team will call you back",
        "repair": "Do you mean tomorrow or the day after, Sir/Ma'am?",
        "robot": "Yes, I'm the digital assistant, Sir/Ma'am. How can I help?",
        "catat": "All noted, Sir/Ma'am, I've passed it to the team and they'll be in touch.",
    },
}


def address_en(register: str | None = None) -> dict[str, str]:
    """English register rows; an unknown register falls back to ``profesional``."""
    reg = register if register in _ADDRESS_EN else "profesional"
    return _ADDRESS_EN[reg]


def address_block(register: str | None = None, locale: str = "en") -> dict[str, str]:
    """Register lines (ack/filler/sapaan/unknown/staf/repair/robot/catat)."""
    reg = _address_or_default(register)
    return _ADDRESS[reg] if _locale(locale) == "id" else _ADDRESS_EN[reg]


# G-05: 1 parafrase per kalimat baku (unknown/staf/catat × 3 register di
# atas); varian[0] = kanonis _ADDRESS (dinamis, tak diduplikasi). Data-only.
_VARIANTS = {
    "kak": {"unknown": "Itu belum tercatat, Kak. Saya catat supaya staf menghubungi?",
            "staf": "Siap Kak, saya catat, nanti staf menghubungi.",
            "catat": "Baik, sudah saya teruskan ke tim ya."},
    "netral": {"unknown": "Itu belum tercatat. Saya catat supaya staf menghubungi?",
               "staf": "Siap, saya catat, nanti staf menghubungi kembali.",
               "catat": "Baik, sudah saya teruskan ke tim."},
    "profesional": {"unknown": "Belum tercatat. Boleh saya catat agar staf menghubungi Anda?",
                    "staf": "Baik, sudah saya catat, staf kami menghubungi Anda.",
                    "catat": "Baik, permintaan Anda sudah saya teruskan ke tim."},
    "bapak_ibu": {"unknown": "Belum tercatat, Pak/Bu. Saya catat supaya staf menghubungi?",
                  "staf": "Siap Pak/Bu, saya catat, staf menghubungi kembali.",
                  "catat": "Baik Pak/Bu, sudah saya teruskan ke tim."},
}

# English paraphrase pool — one alternative per canonical line, same rule as
# ``_VARIANTS`` (no honorifics spoken in English).
_VARIANTS_EN = {
    "kak": {"unknown": "That's not recorded yet. Shall I note it so our staff can call you back?",
            "staf": "Got it, I'll note it down and staff will call you back.",
            "catat": "All right, I've passed it to the team."},
    "netral": {"unknown": "That's not recorded yet. Shall I note it so our staff can call you back?",
               "staf": "Got it, I'll note it down and staff will call back.",
               "catat": "All right, I've passed it to the team."},
    "profesional": {"unknown": "It isn't recorded yet. May I note it so our staff can call you back?",
                    "staf": "Certainly, it's noted and our staff will call you back.",
                    "catat": "Your request has been passed to the team."},
    "bapak_ibu": {"unknown": "That isn't recorded yet, Sir/Ma'am. Shall I note it so our staff can call you back?",
                  "staf": "Certainly, Sir/Ma'am, I've noted it and our staff will call you back.",
                  "catat": "All noted, Sir/Ma'am, it's been passed to the team."},
}


def pick_variant(key: str, call_id: str | None = None, locale: str = "en") -> str:
    """Pilih 1 varian baku deterministik per call_id (sha256 mod N)."""
    loc = _locale(locale)
    reg, _, kind = (key or "").partition(".")
    canon_table = _ADDRESS if loc == "id" else _ADDRESS_EN
    var_table = _VARIANTS if loc == "id" else _VARIANTS_EN
    canon = canon_table.get(reg, {}).get(kind) or canon_table["profesional"].get(kind) or canon_table["profesional"]["unknown"]
    extra = var_table.get(reg, {}).get(kind)
    pool = (canon,) if not extra else (canon, extra)
    return pool[int(hashlib.sha256(f"{key}|{call_id or ''}".encode()).hexdigest(), 16) % len(pool)]


def closing_variant(
    kind: str, register: str | None = "kak", call_id: str | None = None, locale: str = "en",
) -> str:
    """Canonical closing line, or a deterministic paraphrase when ``call_id`` is set.

    Only ``catat``/``unknown``/``staf`` have paraphrases; an unknown kind falls
    back to the professional register's ``unknown`` line.
    """
    # NFX-05-FIX: satu-satunya pemakaian pick_variant di jalur produksi.
    # Tanpa call_id → kanonis (golden aman).
    loc = _locale(locale)
    reg = _address_or_default(register)
    key = f"{reg}.{kind}"
    canon_table = _ADDRESS if loc == "id" else _ADDRESS_EN
    canon = canon_table.get(reg, {}).get(kind)
    if kind not in ("catat", "unknown", "staf") or not canon:
        return canon or canon_table["profesional"]["unknown"]
    if not call_id:
        return canon
    return pick_variant(key, call_id, locale=loc)
