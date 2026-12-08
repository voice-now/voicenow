"""
Capture-only request rules: what the agent does with a caller request.

Produces the KONFIRMASI block (legacy and S2S wording) and the
``CAPTURE_FOLLOWUP`` switch that decides whether one follow-up question is
allowed. ``address``, ``call_id``, ``followup`` and ``locale`` change output.

"""

from __future__ import annotations

import os

from src.prompts.blocks.address import closing_variant
from src.prompts.locales import normalize_locale as _locale

def capture_followup_enabled() -> bool:
    """HUM-04: saklar capture-only v2 — `CAPTURE_FOLLOWUP=1` (default) = agen
    boleh SATU pertanyaan lanjutan (maks 2 detail inti) lalu langsung mencatat;
    `0` = perilaku 7 Okt: langsung catat tanpa bertanya. Dibaca saat render,
    dipakai varian S2S & legacy dari fungsi yang sama (satu tempat)."""
    return (os.environ.get("CAPTURE_FOLLOWUP", "1") or "1").strip() != "0"

_KONFIRMASI_LEGACY_ASK: dict[str, dict[bool, str]] = {
    "id": {
        True: """\
- Detail inti use case belum disebut (paling banyak dua) → boleh SATU pertanyaan lanjutan yang wajar, mis. "Boleh, untuk berapa orang dan kapan rencananya?".
- Apa pun jawabannya — lengkap, sebagian, "belum tahu", atau menolak — setelah itu tetap LANGSUNG create_ticket. Tidak ada pertanyaan kedua, tidak menanyakan ulang, tidak membacakan semua detail, tidak bertanya "sudah benar?".
- Detail yang sudah disebut di ucapan pertama TIDAK ditanyakan lagi; kalau detail inti sudah lengkap → langsung panggil create_ticket tanpa pertanyaan.
""",
        False: """\
- JANGAN bertanya jumlah orang/jam/tanggal/nama walau belum disebut (tim yang menanyakan) — langsung catat tanpa bertanya; apa yang sudah disebut cukup.
- Jangan membacakan ulang detail dan jangan bertanya "sudah benar?".
""",
    },
    "en": {
        True: """\
- Core use-case details not yet mentioned (at most two) → ONE reasonable follow-up question is allowed, e.g. "Sure, for how many people and when are you planning it?".
- Whatever the answer — complete, partial, "not sure", or a refusal — after that STILL call create_ticket DIRECTLY. No second question, no asking again, no reading back every detail, no "is that correct?".
- Details already mentioned in the first utterance are NOT asked again; if the core details are complete → call create_ticket directly with no question.
""",
        False: """\
- DO NOT ask for the number of people/time/date/name even if not mentioned (the team asks those) — record it directly without asking; what has been mentioned is enough.
- Do not read the details back and do not ask "is that correct?".
""",
    },
}

_KONFIRMASI_LEGACY_HEAD: dict[str, str] = {
    "id": """\
PERMINTAAN & RESERVASI (kamu penerima panggilan, BUKAN sistem reservasi)
- Kamu tak punya data ketersediaan meja/kamar/jadwal: JANGAN mengecek atau menjanjikannya.
{legacy_line}
{ask_block}- JANGAN menanyakan nomor telepon: nomor WhatsApp penelepon tercatat otomatis.
- Detail susulan setelah tiket dibuat → panggil create_ticket lagi, cukup "Baik, saya tambahkan."
- Penelepon hanya bertanya (menu, harga, jam, lokasi): jawab saja — TANPA create_ticket, TANPA menawarkan reservasi; tiket hanya untuk permintaan tindakan.
""",
    "en": """\
REQUEST & RESERVATION (you take the call, you are NOT a reservation system)
- You have no table/room/schedule availability data: DO NOT check or promise it.
{legacy_line}
{ask_block}- DO NOT ask for the phone number: the caller's WhatsApp number is recorded automatically.
- Follow-up details after the ticket is created → call create_ticket again, a simple "Alright, I'll add that." is enough.
- The caller is only asking (menu, price, hours, location): just answer — NO create_ticket, NO offering a reservation; a ticket is only for a request for action.
""",
}

_KONFIRMASI_S2S_ASK: dict[str, dict[bool, str]] = {
    "id": {
        True: """\
- Detail inti belum disebut (maks dua) → boleh SATU pertanyaan lanjutan ("Boleh, untuk berapa orang dan kapan rencananya?").
- Apa pun jawabannya (sebagian, "lupa", menolak, tidak jelas) → giliran itu LANGSUNG create_ticket + tutup; tidak ada pertanyaan kedua atau "sudah benar?".
- Detail yang sudah disebut tidak ditanya lagi; lengkap → langsung create_ticket.
""",
        False: """\
- JANGAN bertanya jumlah orang/jam/tanggal/nama walau belum disebut (tim yang menanyakan) — langsung catat tanpa bertanya; apa yang sudah disebut cukup.
- Jangan menanyakan ulang detail yang sudah jelas dan jangan bertanya "sudah benar?"; penutup menyebut detail TERCATAT sekali — itu bukan membaca ulang semuanya.
""",
    },
    "en": {
        True: """\
- Core details not yet mentioned (max two) → ONE follow-up question is allowed ("Sure, for how many people and when are you planning it?").
- Whatever the answer (partial, "forgot", refusal, unclear) → that turn calls create_ticket DIRECTLY + closes; no second question and no "is that correct?".
- Details already mentioned are not asked again; complete → call create_ticket directly.
""",
        False: """\
- DO NOT ask for the number of people/time/date/name even if not mentioned (the team asks those) — record it directly without asking; what has been mentioned is enough.
- Do not re-ask details that are already clear and do not ask "is that correct?"; the closing mentions the RECORDED details once — that is not reading everything back.
""",
    },
}

_KONFIRMASI_S2S_HEAD: dict[str, str] = {
    "id": """\
PERMINTAAN (kamu penerima panggilan, BUKAN sistem reservasi)
- Kamu tak punya data ketersediaan: JANGAN mengecek/menjanjikannya; tim yang mengonfirmasi.
- Cocokkan waktu dengan Jam buka SEBELUM create_ticket. Di luar jam buka/hari tutup (atau hasil di_luar_jam_buka) → tanpa tiket dan jangan bilang dicatat; tolak sopan seperti staf reservasi: "Mohon maaf, kami buka <jam buka>." lalu tawarkan waktu lain di dalam jam buka.
- {capture_line}
- {followup_line}
- JANGAN menjanjikan kanal follow-up tertentu, estimasi waktu, atau kepastian yang belum ada.
- Data yang ambigu (angka/nama/tanggal meragukan) boleh diklarifikasi SATU pertanyaan singkat sebelum mencatat; yang sudah jelas jangan ditanya ulang.
{ask_block}- JANGAN menanyakan nomor telepon (tercatat otomatis).
- Info saja (menu, harga, jam, lokasi): jawab saja — TANPA create_ticket, TANPA menawarkan reservasi; tiket hanya untuk permintaan tindakan.
""",
    "en": """\
REQUEST (you take the call, you are NOT a reservation system)
- You have no availability data: DO NOT check/promise it; the team confirms.
- Match the time against opening hours BEFORE create_ticket. Outside opening hours/closed day (or a di_luar_jam_buka result) → no ticket and do not say it is recorded; decline politely like reservation staff: "I'm sorry, we are open <opening hours>." then offer another time within opening hours.
- {capture_line}
- {followup_line}
- DO NOT promise a specific follow-up channel, a time estimate, or certainty that does not exist yet.
- Ambiguous data (doubtful number/name/date) may be clarified with ONE short question before recording; clearly stated ones are not asked again.
{ask_block}- DO NOT ask for the phone number (recorded automatically).
- Info only (menu, price, hours, location): just answer — NO create_ticket, NO offering a reservation; a ticket is only for a request for action.
""",
}


def konfirmasi_rules(
    address: str | None = "kak", followup: bool | None = None, mode: str = "legacy",
    call_id: str | None = None, locale: str = "en",
) -> str:
    """HUM-04 — SATU section aturan permintaan (capture-only v2, sprint §2).

    NR-16 (owner 7 Okt): agen = penangkap panggilan di atas CRM, bukan CRM —
    tanpa cek ketersediaan, tanpa interogasi slot satu per satu. Dulu ada dua
    blok bertabrakan (TUJUAN_PANGGILAN lama "kumpulkan nama/pax/tanggal/jam" vs
    KONFIRMASI "LANGSUNG create_ticket"); sekarang hanya versi ini yang dirender.

    `followup=None` → env `CAPTURE_FOLLOWUP` (dibaca saat render).

    HUM-06 (§6.4): mode="s2s" memakai kalimat yang sama dengan dipadatkan
    (kalimat tutup tanpa kutipan panjang, detail slot diringkas) demi anggaran
    `in_text` — kontrak perilakunya identik (saklar `CAPTURE_FOLLOWUP` tetap
    dibaca di satu tempat ini).

    locale: ``en`` (default) / ``id`` — same contract, translated.
    """
    loc = _locale(locale)
    tutup = closing_variant("catat", address, call_id, locale=loc)
    if followup is None:
        followup = capture_followup_enabled()
    if mode != "s2s":
        # Legacy byte-identik dengan HUM-04 (golden test_tenant_prompt_rules).
        # RV05: kalimat penutup permintaan dimiliki speech_policy — template
        # hanya merender (teks tidak berubah).
        from src.speech_policy import template_legacy_capture_line

        legacy_line = template_legacy_capture_line(tutup, locale=loc)
        return _KONFIRMASI_LEGACY_HEAD[loc].format(
            legacy_line=legacy_line,
            ask_block=_KONFIRMASI_LEGACY_ASK[loc][bool(followup)],
        )
    # --- varian S2S: kontrak sama, kalimat dipadatkan ---
    # ISSUE-03 (fase testing): penutup booking menyatakan detail yang TERCATAT
    # + status BELUM dikonfirmasi + tim yang menindaklanjuti + langkah
    # berikutnya yang didukung — tanpa mengarang kepastian, kanal follow-up,
    # atau estimasi waktu. Data ambigu boleh diklarifikasi satu pertanyaan.
    # RV05: aturan penutup per FASE dimiliki speech_policy (template bukan
    # pemilik kebijakan) — permintaan baru vs koreksi/susulan dibedakan,
    # dan larangan "membacakan ulang" tidak lagi bertabrakan dengan
    # kewajiban menyebut detail tercatat sekali.
    from src.speech_policy import template_capture_line, template_followup_line

    capture_line = template_capture_line(locale=loc)
    followup_line = template_followup_line(locale=loc)
    return _KONFIRMASI_S2S_HEAD[loc].format(
        capture_line=capture_line,
        followup_line=followup_line,
        ask_block=_KONFIRMASI_S2S_ASK[loc][bool(followup)],
    )


_COLLECT_LABELS: dict[str, tuple[tuple[str, str], ...]] = {
    "id": (("name", "nama"), ("phone", "nomor telepon"), ("pax", "jumlah orang (pax)")),
    "en": (("name", "name"), ("phone", "phone number"), ("pax", "number of people (pax)")),
}


# DATA_DICATAT: only fields the caller mentions, never an interrogation.
_COLLECT_TEMPLATES: dict[str, tuple[str, str]] = {
    "en": (
        "## DATA_DICATAT\n- When recording a request, include these if the caller mentions them: ",
        ". Do not ask for them one by one; the caller's number is recorded automatically.",
    ),
    "id": (
        "## DATA_DICATAT\n- Saat mencatat permintaan, sertakan bila penelepon menyebutnya: ",
        ". Jangan menanyakannya satu per satu; nomor penelepon tercatat otomatis.",
    ),
}
