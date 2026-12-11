"""NR-02 — kalimat runtime yang diucapkan pipeline (bukan LLM), per bahasa panggilan.

Satu tempat untuk teks yang dulu tersebar sebagai literal Indonesia + "Kak"
(fallback kosong, dst.). Bahasa di luar id/en jatuh ke en — penelepon asing
lebih mungkin paham Inggris daripada Indonesia. Tanpa bahasa eksplisit,
default-nya kini ``en`` (English-first); teks Indonesia tetap utuh dan dipakai
saat pemanggil mengirim ``lang="id"``.
"""
from __future__ import annotations

# Handset 21 Okt: pembuka "Maaf" membuat suara Omni bernada sedih/tertahan
# (penilaian pemilik) — versi id netral-positif.
PHRASES: dict[str, dict[str, str]] = {
    # LLM gagal/kosong tanpa tool — penelepon perlu mengulang.
    "fallback_llm": {
        "id": "Koneksi saya sempat terputus sebentar, boleh diulangi?",
        "en": "Sorry, I lost you for a second. Could you say that again?",
    },
    # Giliran ber-tool tanpa jawaban (insiden 6 Okt) — jujur + langkah berikut.
    "fallback_tool": {
        "id": "Info itu belum bisa saya pastikan sekarang. Mau saya catat supaya staf kami menghubungi Anda?",
        "en": "Sorry, I can't confirm that right now. Shall I note it so our staff can get back to you?",
    },
    # NR-18: penelepon bicara (≥1,2 dtk audio) tapi STT kosong — dulu agen diam
    # (uji WA 7 Okt: 2 giliran hilang, t_stt 4,6 & 5,9 dtk).
    "repair_unclear": {
        "id": "Suaranya kurang jelas, boleh diulangi?",
        "en": "Sorry, I didn't catch that. Could you say it again?",
    },
    # NR-05: penelepon hanya "iya/oke" setelah pernyataan agen — undang lanjut.
    "backchannel_ack": {
        "id": "Iya, silakan.",
        "en": "Mm-hm, go ahead.",
    },
    # HUM-07 (§6.5): frasa tunggu jalur S2S — diputar dari cache WAV suara omni
    # (Rizky) bila model tidak sempat mengucap ack setelah tool call. Dulu
    # Cartesia ("Siti") → dua suara dalam satu panggilan.
    "wait_s2s": {
        "id": "Sebentar ya, saya cek dulu.",
        "en": "One moment, let me check.",
    },
    # HUM-07 (§6.5): pamit sebelum hangup idle (frasa tetap suara omni, cache).
    "idle_farewell": {
        "id": "Baik, kalau begitu saya tutup dulu ya. Terima kasih sudah menghubungi.",
        "en": "Alright, I'll let you go then. Thank you for calling.",
    },
}

# G-04 (konsistensi register): pool idle/ack dipartisi per register × bahasa.
# Satu panggilan = SATU register (dari `identity.address_register`), jadi tidak
# ada lagi `random.choice` lintas-register. Makna kalimat tak berubah — hanya
# bentuk sapaan yang dikunci per register. Struktur: [register][lang].
IDLE_PROMPTS: dict[str, dict[str, tuple[str, ...]]] = {
    "kak": {
        "id": (
            "Halo Kak, masih tersambung?",
            "Saya masih di sini Kak kalau ada yang perlu dibantu.",
            "Halo Kak? Kalau masih ada di sana, silakan sebutkan keperluannya.",
        ),
        "en": (
            "Hello, are you still there?",
            "I'm still here if you need anything.",
            "Hello? If you're still there, just let me know how I can help.",
        ),
    },
    "netral": {
        "id": (
            "Halo, masih tersambung?",
            "Saya masih di sini kalau ada yang perlu dibantu.",
            "Halo? Kalau masih ada di sana, silakan sebutkan keperluannya.",
        ),
        "en": (
            "Hello, are you still there?",
            "I'm still here if you need anything.",
            "Hello? If you're still there, just let me know how I can help.",
        ),
    },
    "profesional": {
        "id": (
            "Halo, apakah masih tersambung?",
            "Saya masih di sini apabila ada yang perlu dibantu.",
            "Halo? Apabila masih tersambung, silakan sampaikan keperluannya.",
        ),
        "en": (
            "Hello, are you still there?",
            "I'm still here if you need anything.",
            "Hello? If you're still there, just let me know how I can help.",
        ),
    },
    "bapak_ibu": {
        "id": (
            "Halo Bapak/Ibu, masih tersambung?",
            "Saya masih di sini Bapak/Ibu kalau ada yang perlu dibantu.",
            "Halo Bapak/Ibu? Kalau masih tersambung, silakan sebutkan keperluannya.",
        ),
        "en": (
            "Hello, are you still there?",
            "I'm still here if you need anything.",
            "Hello? If you're still there, just let me know how I can help.",
        ),
    },
}

# Kompat mundur: bentuk lama `IDLE_PROMPTS[lang]` = register kak (jalur lama
# memanggil `.get(lang)` tanpa register). Dihapus saat task 5 mendarat.
IDLE_PROMPTS_BY_LANG: dict[str, tuple[str, ...]] = {
    "id": IDLE_PROMPTS["kak"]["id"],
    "en": IDLE_PROMPTS["kak"]["en"],
}


# NR-07: frasa tunggu pipeline saat pencarian lambat — dipartisi per register
# (alasan sama seperti IDLE_PROMPTS). SENGAJA pendek: jawaban antre di
# belakangnya, jadi durasi frasa = tunda tambahan. Terukur Cartesia sonic-3.5
# (Siti) 6 Okt: "Sebentar, saya carikan ya." 2,1 dtk ucapan (menunda jawaban
# ±1,7 dtk) vs "Sebentar ya." 1,1 dtk · "Saya cek dulu." 1,3 dtk ·
# "One moment." 0,7 · "Let me check." 0,6.
ACK_PHRASES: dict[str, dict[str, tuple[str, ...]]] = {
    "kak": {
        "id": ("Sebentar ya Kak.", "Saya cek dulu ya Kak."),
        "en": ("One moment.", "Let me check."),
    },
    "netral": {
        "id": ("Sebentar ya.", "Saya cek dulu."),
        "en": ("One moment.", "Let me check."),
    },
    "profesional": {
        "id": ("Mohon menunggu sebentar.", "Saya cek terlebih dahulu."),
        "en": ("One moment, please.", "Let me check that for you."),
    },
    "bapak_ibu": {
        "id": ("Sebentar ya, Pak/Bu.", "Saya cek dulu ya, Pak/Bu."),
        "en": ("One moment.", "Let me check."),
    },
}

# Kompat mundur: bentuk lama `ACK_PHRASES[lang]` = register netral
# (frasa lama netral, tanpa sapaan). Dihapus saat task 5 mendarat.
ACK_PHRASES_BY_LANG: dict[str, tuple[str, ...]] = {
    "id": ACK_PHRASES["netral"]["id"],
    "en": ACK_PHRASES["netral"]["en"],
}


def _register_or_default(register: str | None) -> str:
    """Register tak dikenal → `profesional` (ikut `_address_or_default`)."""
    return register if register in ACK_PHRASES else "profesional"


# NFX-04-FIX: daftar prewarm cache idle = union pool runtime (semua register
# × id/en) supaya frasa `_s2s_idle_speak` selalu HIT apa pun register panggilan.
def prewarm_idle_texts() -> tuple[str, ...]:
    """Semua teks idle runtime: union `idle_pool` 4 register × id/en (urut stabil)."""
    seen: list[str] = []
    for reg in ("kak", "netral", "profesional", "bapak_ibu"):
        for lang in ("id", "en"):
            for t in idle_pool(lang, reg):
                if t not in seen:
                    seen.append(t)
    return tuple(seen)


def s2s_fixed_phrase_texts() -> list[str]:
    """Frasa tetap jalur S2S yang diputar dari cache: tunggu pasca-tool, idle, pamit (id & en).

    Satu sumber untuk container WA (`main`) dan demo web (`demo_agent`) —
    frasa yang tidak ada di cache dilewati, jadi penelepon mendengar hening."""
    texts = [*(PHRASES.get("wait_s2s") or {}).values(), *(PHRASES.get("idle_farewell") or {}).values()]
    return texts + [t for t in prewarm_idle_texts() if t not in texts]


def ack_pool(lang: str | None, register: str | None = None) -> tuple[str, ...]:
    """Pool frasa tunggu untuk (register, bahasa) — tanpa acak."""
    reg = _register_or_default(register)
    lang_key = (lang or "en").strip().lower()[:2]
    return ACK_PHRASES[reg].get(lang_key, ACK_PHRASES[reg]["en"])


def idle_pool(lang: str | None, register: str | None = None) -> tuple[str, ...]:
    """Pool idle prompt untuk (register, bahasa) — tanpa acak."""
    reg = _register_or_default(register)
    lang_key = (lang or "en").strip().lower()[:2]
    return IDLE_PROMPTS[reg].get(lang_key, IDLE_PROMPTS[reg]["en"])


def ack_phrase(lang: str | None, last: str | None = None, register: str | None = None) -> str:
    import random

    pool = ack_pool(lang, register)
    choices = [x for x in pool if x != last] or list(pool)
    return random.choice(choices)


def idle_phrase(lang: str | None, register: str | None = None) -> str:
    import random

    pool = idle_pool(lang, register)
    return random.choice(pool) if pool else "Hello, are you still there?"


def phrase(key: str, lang: str | None, register: str | None = None) -> str:
    """Teks runtime utk (key, bahasa). EN `fallback_tool` ikut register panggilan."""
    if (lang or "en").strip().lower()[:2] == "en" and key == "fallback_tool":
        from src.prompts.templates import address_en

        return address_en(register)["unknown"]
    table = PHRASES[key]
    return table.get((lang or "en").strip().lower()[:2], table["en"])
