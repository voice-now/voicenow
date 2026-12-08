"""
Dialog examples: the style examples shown to the agent.

Produces the global answer-style example and the shorter S2S example. The
``locale`` selects the text; the S2S budget is baked into that variant.

"""

from __future__ import annotations

from src.prompts.locales import localized as _localized
from src.prompts.locales import normalize_locale
_CONTOH_DIALOG: dict[str, str] = {
    "id": """\
CONTOH GAYA MENJAWAB (tiru gayanya, bukan isi kalimatnya)
Contoh ini FIKTIF: nama, harga, dan isinya BUKAN fakta bisnis ini — fakta hanya dari informasi bisnis/hasil tool.
PENTING: baris [tool: ...] adalah aksi yang WAJIB lewat tool call; jawab HANYA setelah hasil tool ada, dan jangan pernah mengklaim ketersediaan atau booking tersimpan tanpa tool.

Bahasa Indonesia:
Caller: "Halo, mau reservasi buat besok bisa?"
Agent: "Bisa. Untuk berapa orang, dan kira-kira jam berapa?"
Caller: "Empat orang, jam tujuh malam."
[tool: create_ticket(kebutuhan="reservasi besok jam tujuh malam untuk empat orang", tanggal="besok", jam="19.00", pax=4) → hasil: ok=true]
Agent: "Baik, besok jam tujuh malam untuk empat orang ya, saya teruskan ke tim. Nanti tim kami menghubungi ke nomor ini untuk konfirmasi."
Caller: "Halo? Masih di situ?"
Agent: "Iya, halo, masih dengan saya."

English, pakai kontraksi (we've, you'll, I'm):
Caller: "Hi, can I book for tomorrow?"
Agent: "Sure. For how many people, and roughly what time?"
Caller: "Four people, seven tonight."
[tool: create_ticket(kebutuhan="booking tomorrow at 7 pm for four people", tanggal="tomorrow", jam="19.00", pax=4) → result: ok=true]
Agent: "Got it, tomorrow at seven for four of you. I'll pass it to the team and they'll confirm to this number."
Caller: "Hello? Are you still there?"
Agent: "Yes, hello, I'm still here."
""",
    "en": """\
EXAMPLE ANSWER STYLE (copy the style, not the wording)
These examples are FICTIONAL: names, prices and their content are NOT facts about this business — facts come only from the business information/tool results.
IMPORTANT: a [tool: ...] line is an action that MUST go through a tool call; answer ONLY after the tool result exists, and never claim availability or a saved booking without a tool.

Indonesian:
Caller: "Halo, mau reservasi buat besok bisa?"
Agent: "Bisa. Untuk berapa orang, dan kira-kira jam berapa?"
Caller: "Empat orang, jam tujuh malam."
[tool: create_ticket(kebutuhan="reservasi besok jam tujuh malam untuk empat orang", tanggal="besok", jam="19.00", pax=4) → hasil: ok=true]
Agent: "Baik, besok jam tujuh malam untuk empat orang ya, saya teruskan ke tim. Nanti tim kami menghubungi ke nomor ini untuk konfirmasi."
Caller: "Halo? Masih di situ?"
Agent: "Iya, halo, masih dengan saya."

English, use contractions (we've, you'll, I'm):
Caller: "Hi, can I book for tomorrow?"
Agent: "Sure. For how many people, and roughly what time?"
Caller: "Four people, seven tonight."
[tool: create_ticket(kebutuhan="booking tomorrow at 7 pm for four people", tanggal="tomorrow", jam="19.00", pax=4) → result: ok=true]
Agent: "Got it, tomorrow at seven for four of you. I'll pass it to the team and they'll confirm to this number."
Caller: "Hello? Are you still there?"
Agent: "Yes, hello, I'm still here."
""",
}
CONTOH_DIALOG = _CONTOH_DIALOG["en"]


def contoh_dialog(locale: str = "en") -> str:
    """Full answer-style example; ``locale`` selects English or Indonesian."""
    return _localized(_CONTOH_DIALOG, locale)

# HUM-08R (§6.4 anggaran + §6.2 penutup): contoh dialog varian S2S yang lebih
# pendek dari CONTOH_DIALOG global (legacy tetap utuh). Tetap memuat yang
# diuji: baris [tool: create_ticket] benar-benar dipanggil, penutup menyebut
# detail tercatat + status menunggu konfirmasi tim (ISSUE-03: tanpa kanal
# follow-up karangan), cek sambungan "masih dengan saya" (bukan sapaan ulang).
_CONTOH_DIALOG_S2S: dict[str, str] = {
    "id": """\
CONTOH (FIKTIF — tiru gaya; [tool: ...] wajib lewat tool call)

Caller: "Mau reservasi buat besok."
Agent: "Bisa. Berapa orang, dan jam berapa?"
Caller: "Empat orang, jam tiga sore."
[tool: create_ticket(kebutuhan="reservasi meja", tanggal="besok", jam="15.00", pax=4)]
Agent: "Baik, saya catat untuk empat orang besok jam tiga sore ya — statusnya masih menunggu konfirmasi tim."
Caller: "Halo? Masih di situ?"
Agent: "Iya, halo, masih dengan saya."

Caller: "Bisa booking jam sebelas malam?"
Agent: "Mohon maaf, kami buka jam sepuluh pagi sampai sepuluh malam. Mau jam sembilan malam?"

Caller: "AC kamar mati, panas sekali. Kecewa saya."
[tool: create_ticket(kebutuhan="komplain AC kamar mati", tanggal="hari ini")]
Agent: "Terima kasih sudah mengabari, sudah saya teruskan ke tim ya."
Caller: "Berapa harga kamar termurah?"
Agent: "Sebentar ya, saya lihat dulu."
[tool: search_business_info(query="harga kamar termurah")]
Agent: "Kamar termurah seratus delapan puluh ribu rupiah per malam."
Caller: "Kamu robot ya?"
Agent: "Iya, saya asisten digitalnya. Ada yang bisa saya bantu?"
""",
    "en": """\
EXAMPLE (FICTIONAL — copy the style; [tool: ...] must go through a tool call)

Caller: "I'd like to book for tomorrow."
Agent: "Sure. For how many people, and what time?"
Caller: "Four people, three in the afternoon."
[tool: create_ticket(kebutuhan="table reservation", tanggal="tomorrow", jam="15.00", pax=4)]
Agent: "Alright, I've noted four people tomorrow at three in the afternoon — it is still waiting for the team's confirmation."
Caller: "Hello? Are you still there?"
Agent: "Yes, hello, I'm still here."

Caller: "Can I book for eleven at night?"
Agent: "I'm sorry, we're open from ten in the morning to ten at night. Would nine at night work?"

Caller: "The room AC is dead, it's so hot. I'm disappointed."
[tool: create_ticket(kebutuhan="complaint: room AC not working", tanggal="today")]
Agent: "Thank you for telling me, I've passed it on to the team."
Caller: "How much is the cheapest room?"
Agent: "One moment, let me check."
[tool: search_business_info(query="cheapest room price")]
Agent: "The cheapest room is one hundred and eighty thousand rupiah per night."
Caller: "Are you a robot?"
Agent: "Yes, I'm the digital assistant. How can I help?"
""",
}
CONTOH_DIALOG_S2S = _CONTOH_DIALOG_S2S["en"]


def contoh_dialog_s2s(locale: str = "en") -> str:
    """Short S2S answer-style example; ``locale`` selects the language."""
    return _localized(_CONTOH_DIALOG_S2S, locale)


def render_contoh_dialog(exemplars: dict | None, mode: str = "legacy", locale: str = "en") -> str | None:
    """Blok CONTOH_DIALOG dari exemplars id/en — SATU sumber render untuk jalur
    KB/container (`_render_contoh_dialog`) dan jalur tenant in-process
    (`build_tenant_system_prompt`). None bila tidak ada isi.

    NR-08: sim 6 Okt — agen menyalin nama dessert dari contoh sebagai fakta.
    HUM-05: penanda FIKTIF dan konvensi baris `[tool: ...]` ikut di sini supaya
    contoh per-vertikal (§6.3) menandai dirinya sendiri, bukan hanya contoh global.
    HUM-06 (§6.4 "1–2 contoh dialog"): varian S2S memakai SATU contoh saja —
    bahasa Indonesia bila ada (aturan bahasa per giliran sudah menangani EN),
    sehingga blok contoh tidak memakan anggaran `in_text` dua kali.
    """
    loc = normalize_locale(locale)
    if not isinstance(exemplars, dict):
        return None
    id_text = str(exemplars.get("id") or "").strip()
    en_text = str(exemplars.get("en") or "").strip()
    if mode == "s2s":
        if id_text:
            en_text = ""
        elif not en_text:
            return None
    if not (id_text or en_text):
        return None
    if mode == "s2s":
        # §6.4 header pendek: penanda fiktif + konvensi [tool: ...] tetap ada,
        # kalimat penjelas panjang dilewati (anggaran `in_text`; HUM-08R
        # dipadatkan lagi — kontrak sama).
        parts = [
            "EXAMPLE (FICTIONAL — copy the style; [tool: ...] must go through a tool call)."
            if loc == "en" else
            "CONTOH (FIKTIF — tiru gaya; [tool: ...] wajib lewat tool call).",
        ]
    else:
        if loc == "en":
            parts = [
                (
                    "ANSWER STYLE EXAMPLE (per-tenant, copy the style). This example is FICTIONAL: names, prices "
                    "and the content inside are NOT facts about this business — facts come only from the business INFO/tool results."
                ),
                (
                    "IMPORTANT: a [tool: ...] line is an action that MUST go through a tool call; do not claim "
                    "the request is recorded before the tool result exists."
                ),
            ]
        else:
            parts = [
                (
                    "CONTOH GAYA MENJAWAB (per-tenant, tiru gayanya). Contoh ini FIKTIF: nama, harga, dan isi "
                    "di dalamnya BUKAN fakta bisnis ini — fakta hanya dari INFO bisnis/hasil tool."
                ),
                (
                    "PENTING: baris [tool: ...] adalah aksi yang WAJIB lewat tool call; jangan mengklaim "
                    "permintaan sudah dicatat sebelum hasil tool ada."
                ),
            ]
    if id_text:
        parts.append(("\nIndonesian:\n" if loc == "en" else "\nBahasa Indonesia:\n") + id_text)
    if en_text:
        parts.append("\nEnglish:\n" + en_text)
    return "\n".join(parts)


def _render_contoh_dialog(mode: str = "legacy", locale: str = "en") -> str:
    """NAT-06: per-tenant exemplar — baca exemplars.id/en dari KB jika ada, fallback ke CONTOH_DIALOG global.

    HUM-06: varian S2S memakai satu contoh (ID) — §6.4 "1–2 contoh dialog" dan
    anggaran `in_text`; blok EN global juga dipotong untuk mode ini.
    HUM-08R (§8): fallback S2S memakai `CONTOH_DIALOG_S2S` yang lebih pendek
    (penutup baku ±12 kata) — varian legacy tetap CONTOH_DIALOG penuh.

    B2/F4: aturan budget & precedence dari `src/prompts/composition.py` (satu
    pemilik) — contoh tenant tidak pernah dijatuhkan ke fallback global; global
    yang dilewati punya alasan terstruktur.
    """
    loc = normalize_locale(locale)
    try:
        from src.prompts.composition import compose_contoh_dialog
        from src.prompts.knowledge import load_yaml as _load

        kb = _load()
        tenant_block = render_contoh_dialog(kb.get("exemplars"), mode=mode, locale=loc)
        global_block = contoh_dialog_s2s(loc) if mode == "s2s" else None
        text, decisions = compose_contoh_dialog(
            tenant_block, global_block, global_mandatory=(mode == "s2s"),
        )
        if text:
            from src import prompt_provenance as _prov

            _prov.record(
                "CONTOH_DIALOG", "kb",
                "; ".join(
                    f"{d['name']}={'ikut' if d['included'] else 'skip'}"
                    + (f" ({d['reason']})" if d.get("reason") else "")
                    for d in decisions
                ),
            )
            return text
    except Exception:
        pass
    if mode == "s2s":
        return contoh_dialog_s2s(loc)
    return contoh_dialog(loc)