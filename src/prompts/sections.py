"""Compose system prompt from ordered SECTIONS list. One section = (name, render_fn)."""

from __future__ import annotations

import os

from typing import Callable

from src.prompts import knowledge
from src.prompts.context_blocks import context_block
from src.prompts.intent_router import select_sections
from src.prompts.templates import (
    ADDRESS_REGISTERS,
    PERSONALITY_BLOCKS,
    agent_name_for_voice,
    angka_rules,
    angka_rules_s2s,
    aturan_tool_s2s,
    bahasa_rules,
    bicara_rules,
    contoh_dialog,
    contoh_dialog_s2s,
    konfirmasi_rules,
    markup_rules,
    normalize_locale,
    panduan_suara_s2s,
    personality_block,
    persona_template,
    situasi_mini_s2s,
    situasi_rules,
    staff_persona_s2s,
)

# tools module is created in Task 3. Until then, _build_tools_section raises on
# call. Imported lazily inside the function so package import doesn't depend on it.

DEFAULT_PERSONA = {
    "agent_name": "Rina",
    "business_name": "Villa Demo Seminyak",
    "location": "Seminyak, Bali",
}

# ponytail: PERSONA and TOOLS sections are lambdas — closures over module-level
# data. No state, no I/O. Keeps SECTIONS pure & trivially testable.


def agent_name_s2s(name: str | None, business_name: str | None = None) -> str:
    """HUM-06 (§6.4): nama agen yang diucapkan harus cocok suara —
    `identity.agent_name` kosong ATAU sama dengan nama bisnis (patologi
    onboarding, §5.3: "Kamu adalah This is Bali, asisten restoran…") → env
    `OMNI_AGENT_NAME`, default nama suara `Rizky`."""
    return agent_name_for_voice(name, business_name)


def _render_persona(
    personality_override: str | None = None,
    mode: str = "legacy",
    agent_name: str | None = None,
    locale: str = "en",
) -> str:
    """B2B-07: identitas bisnis datang dari knowledge.yaml `identity`, bukan
    hardcode Python. DEFAULT_PERSONA hanya fallback untuk key yang tak ada.

    Explicit agent_name overrides the spoken identity itself; token substitution
    later also covers authored examples. None retains the existing KB identity.

    MKT-01: `personality_override` non-None mengganti personality dari
    identity KB untuk build ini (None = perilaku lama). String kosong = tanpa
    blok personality — dipakai build_system_prompt saat `tone` eksplisit agar
    blok tone tidak dobel dengan identity.personality.

    HUM-06 (§6.1/§6.4): mode="s2s" memakai bentuk STAF ("Kamu adalah {nama},
    staf yang mengangkat telepon di {bisnis}"), tanpa paragraf "Tentang bisnis"
    (fakta bisnis ada di INFO INTI) — dan nama hasil `agent_name_s2s` supaya
    yang diucapkan cocok dengan suara. Legacy byte-identik.
    """
    import os
    from src.prompts.knowledge import identity

    ident = dict(identity())
    ident["business_name"] = ident.pop("name", None) or DEFAULT_PERSONA["business_name"]
    merged = {**DEFAULT_PERSONA, **ident}
    explicit_name = agent_name.strip() if isinstance(agent_name, str) else ""
    if explicit_name:
        merged["agent_name"] = explicit_name
    loc = normalize_locale(locale)
    if mode == "s2s":
        merged["agent_name"] = agent_name_s2s(explicit_name or ident.get("agent_name"), merged["business_name"])
        # §6.4 "buang aturan TTS/tanda seru": blok personality KB (Sapaan/nada +
        # aturan tanda baca untuk TTS legacy) dilewati — perilaku suara diatur
        # panduan suara §6.1 + register di dalamnya. `tone` eksplisit dari admin
        # (jalur demo) tetap ditambahkan build_system_prompt di luar sini.
        return staff_persona_s2s(loc).format(**merged)
    vertical = os.environ.get("TENANT_VERTICAL")
    base: str | None = None
    if vertical:
        # TODO(en): `prompt_layer.persona_template` comes from data/profiles/*.yaml
        # (Indonesian content, tenant-editable). It is data, not template code, so
        # the English prompt still uses the stored Indonesian persona for verticals.
        try:
            import re as _re

            if not _re.fullmatch(r"[a-z_]{1,40}", vertical):
                raise ValueError("unknown vertical")
            from src.booking import load_profile

            profile = load_profile(vertical)
            tmpl = (profile.get("prompt_layer") or {}).get("persona_template")
            if isinstance(tmpl, str) and tmpl.strip():
                base = tmpl.format(**merged)
        except Exception:
            pass
    if base is None:
        base = persona_template(loc).format(**merged)
    personality = (
        personality_override
        if personality_override is not None
        else ident.get("personality")
    )
    if isinstance(personality, str) and personality in PERSONALITY_BLOCKS:
        base = base + "\n" + personality_block(personality, _kb_address(), locale=loc)
    about = str(ident.get("description") or "").strip()
    if about:
        head = "About the business: " if loc == "en" else "Tentang bisnis: "
        base = base + f"\n{head}{about}"
    return base


_PERSONA_FN: Callable[[], str] = _render_persona


def _render_goal(mode: str = "legacy") -> str | None:
    """BT-04: section TUJUAN_PANGGILAN dari call_goal profil vertical.

    Hanya dirender bila vertical di-pin server (contextvar/env — container
    tenant & call tenant in-process). Tanpa pin / profil tidak bisa dimuat →
    None → section di-skip build_system_prompt → byte-identik dengan perilaku
    lama (demo/eval tak tersentuh).

    HUM-06 (§6.4 anggaran): varian S2S hanya memuat `rules_id` (jenis
    permintaan + detail inti + batasan) — `output_id` yang panjang dilewati
    karena isinya berulang di rules; legacy tetap byte-identik.
    """
    # TODO(en): `call_goal.output_id`/`rules_id` are Indonesian data from
    # data/profiles/*.yaml; translating them is a content change, not a template
    # change, so both locales render the stored text as-is.
    import os

    try:
        vertical = os.environ.get("TENANT_VERTICAL") or None
        if not vertical:
            from src.booking import pinned_vertical

            vertical = pinned_vertical()
        if not vertical:
            return None
        from src.booking import load_profile

        prof = load_profile(vertical)
    except Exception:
        return None
    goal = prof.get("call_goal") if isinstance(prof.get("call_goal"), dict) else {}
    output = str(goal.get("output_id") or "").strip()
    rules = [r.strip() for r in (goal.get("rules_id") or []) if isinstance(r, str) and r.strip()]
    if mode == "s2s":
        return "\n".join(f"- {r}" for r in rules) if rules else None
    if not output:
        return None
    lines = [output]
    for r in rules:
        lines.append(f"- {r}")
    return "\n".join(lines)


_GOAL_FN: Callable[[], str | None] = _render_goal


def _kb_address() -> str:
    """NAR-01 + FX-05: register sapaan dari KB.

    Urutan: identity.address_register (field khusus) → legacy
    identity.address bila nilainya register valid → default "profesional".
    identity.address kini MURNI teks lokasi (ditulis onboarding/provision) —
    dulu dual-use sehingga register semua tenant jatuh ke fallback "kak".
    Default "profesional" = keputusan owner 29 Sep (Kak dianggap tidak
    seprofesional resepsionis).
    """
    try:
        ident = knowledge.load_yaml().get("identity", {}) or {}
    except Exception:
        return "profesional"
    reg = ident.get("address_register")
    if reg in ADDRESS_REGISTERS:
        return reg
    legacy = ident.get("address")
    if legacy in ADDRESS_REGISTERS:
        return legacy
    return "profesional"


def _render_bicara(mode: str = "legacy", locale: str = "en") -> str:
    """NAT-06: BICARA_RULES + verbosity hint dari KB identity.verbosity.
    VP-04: + MARKUP_RULES (markup TTS aman) disambung di ekor section —
    ATURAN_BICARA ALWAYS_ON sehingga selalu ter-render untuk semua intent,
    dan MARKUP tidak jadi section terpisah agar intent_router.py (di luar
    lingkup file VP-04) tidak perlu diubah.
    NAR-01: register sapaan dari identity.address (default "kak" = konstanta
    asli byte-identik).
    HUM-04: varian S2S tanpa aturan TTS/markup/tanda seru (omni tidak
    merendernya) — aturan itu hanya untuk varian legacy.
    HUM-06 (§6.1): varian S2S = PANDUAN SUARA (≤ ±25 baris) — menggantikan
    ATURAN_BICARA legacy; aturan "DILARANG kalimat penunda" legacy diganti
    aturan ack §6.5 di section TOOL. ISSUE-03: verbosity KB ikut dirender di
    S2S (dulu early-return membuat setting seimbang mati untuk S2S)."""
    loc = normalize_locale(locale)
    if mode == "s2s":
        try:
            verb = knowledge.load_yaml().get("identity", {}).get("verbosity")
        except Exception:
            verb = None
        return (panduan_suara_s2s(_kb_address(), verbosity=verb, locale=loc)
                + "\n" + situasi_mini_s2s(_kb_address(), locale=loc))
    from src.prompts.tts import tts_markup_allowed

    # NR-08: aturan sound-tag hanya untuk TTS yang memutarnya (MiniMax speech-2.8).
    _markup = tts_markup_allowed()
    base = bicara_rules(_kb_address(), markup=_markup, mode=mode, locale=loc)
    try:
        from src.prompts.knowledge import load_yaml as _load
        kb = _load()
        verb = kb.get("identity", {}).get("verbosity")
        _verbosity_notes = {
            "id": {
                "ringkas": "\n- VERBOSITAS ringkas: langsung, padat, tanpa basa-basi, 1–3 kalimat.",
                "hangat": "\n- VERBOSITAS hangat: lebih bercerita, boleh 2 kalimat untuk pembuka/penutup, tetap 1–3 kalimat.",
                "seimbang": "\n- VERBOSITAS seimbang: mengalir natural, hangat tapi tidak bertele-tele, 1–3 kalimat.",
            },
            "en": {
                "ringkas": "\n- VERBOSITY concise: direct, dense, no small talk, 1–3 sentences.",
                "hangat": "\n- VERBOSITY warm: a little more story, 2 sentences are fine for the opening/closing, still 1–3 sentences.",
                "seimbang": "\n- VERBOSITY balanced: natural flow, warm but not long-winded, 1–3 sentences.",
            },
        }
        if isinstance(verb, str) and verb in _verbosity_notes[loc]:
            base += _verbosity_notes[loc][verb]
    except Exception:
        pass
    return base + "\n" + markup_rules(loc) if _markup else base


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


_BICARA_FN: Callable[[], str] = _render_bicara
_BAHASA_FN: Callable[[], str] = lambda: bahasa_rules()  # varian legacy (default)
_SITUASI_FN: Callable[[], str] = lambda: situasi_rules(_kb_address())
_CONTOH_DIALOG_FN: Callable[[], str] = _render_contoh_dialog
_KONFIRMASI_FN: Callable[[], str] = lambda: konfirmasi_rules(_kb_address())
_ANGKA_FN: Callable[[], str] = lambda: angka_rules()


def _render_info_inti() -> str:
    """HUM-06 (§6.4): INFO INTI — fakta KB yang boleh dijawab LANGSUNG tanpa
    tool (alamat, jam buka, parkir, kontak/pembayaran, menu andalan)."""
    return knowledge.render_info_inti()


def _render_angka(mode: str = "legacy", locale: str = "en") -> str:
    """HUM-06: angka ringkas varian S2S; legacy tetap ANGKA_RULES penuh."""
    loc = normalize_locale(locale)
    return angka_rules_s2s(loc) if mode == "s2s" else angka_rules(loc)


_MODE_SECTIONS: dict[str, Callable[[str, str], str]] = {
    # PERSONA: cabang persona_override/tone di build_system_prompt menang; di
    # luar itu varian S2S memakai bentuk staf + nama selaras suara (§6.1/§6.4).
    "PERSONA": lambda mode, locale: _render_persona(mode=mode, locale=locale),
    "TUJUAN_PANGGILAN": lambda mode, locale: _render_goal(mode),
    "ATURAN_BICARA": _render_bicara,
    "BAHASA": lambda mode, locale: bahasa_rules(mode, locale=locale),
    "SITUASI": lambda mode, locale: situasi_rules(_kb_address(), locale=locale),
    "KONFIRMASI": lambda mode, locale: konfirmasi_rules(_kb_address(), mode=mode, locale=locale),
    "ANGKA": _render_angka,
    "CONTOH_DIALOG": _render_contoh_dialog,
    # TOOL: cabang `_tools is not None` di build_system_prompt menangani
    # allowed_tools; lambda ini = render TOOL tanpa filter (mode-aware).
    "TOOL": lambda mode, locale: _build_tools_section(mode=mode, locale=locale),
}

# B2B-03: time-context. Per-call render — dipanggil ulang setiap
# build_system_prompt(), tidak ada caching. TZ via env AGENT_TZ.
_ID_HARI = {0: "Senin", 1: "Selasa", 2: "Rabu", 3: "Kamis",
            4: "Jumat", 5: "Sabtu", 6: "Minggu"}
_ID_BULAN = {1: "Januari", 2: "Februari", 3: "Maret", 4: "April", 5: "Mei",
             6: "Juni", 7: "Juli", 8: "Agustus", 9: "September",
             10: "Oktober", 11: "November", 12: "Desember"}
_EN_HARI = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday",
            4: "Friday", 5: "Saturday", 6: "Sunday"}
_EN_BULAN = {1: "January", 2: "February", 3: "March", 4: "April", 5: "May",
             6: "June", 7: "July", 8: "August", 9: "September",
             10: "October", 11: "November", 12: "December"}


def _now(tz):
    """Seam untuk testability — test monkeypatch ini, bukan jam sistem."""
    from datetime import datetime
    return datetime.now(tz)


_WAKTU_FN: Callable[[], str] = lambda: _render_waktu()


def _render_waktu(locale: str = "en") -> str:
    from zoneinfo import ZoneInfo
    import os
    # label = tz.key mentah, bukan "WITA" — benar otomatis saat AGENT_TZ override.
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    now = _now(tz)
    if normalize_locale(locale) == "en":
        hari = _EN_HARI[now.weekday()]
        bulan = _EN_BULAN[now.month]
        return (
            "CURRENT TIME\n"
            f"- Right now it is {hari}, {now.day} {bulan} {now.year}, "
            f"{now.hour:02d}.{now.minute:02d} ({tz.key}).\n"
            "- Use this as the reference for 'today', 'tomorrow', 'this weekend', directly, "
            "without asking the caller to repeat a date that is already clear."
        )
    hari = _ID_HARI[now.weekday()]
    bulan = _ID_BULAN[now.month]
    return (
        "WAKTU SAAT INI\n"
        f"- Sekarang {hari}, {now.day} {bulan} {now.year}, "
        f"jam {now.hour:02d}.{now.minute:02d} ({tz.key}).\n"
        "- Pakai ini sebagai acuan 'hari ini', 'besok', 'akhir pekan', langsung tanpa "
        "meminta penelepon mengulang tanggal yang sudah jelas."
    )


def _tz_wib_label(tz, cur) -> str:
    """Label zona lokal Indonesia dari offset: +7 WIB, +8 WITA, +9 WIT.
    Di luar itu kunci tz mentah — jangan mengarang label."""
    try:
        off = tz.utcoffset(cur.replace(tzinfo=tz))
        hours = int((off.total_seconds() if off else 0) // 3600)
        return {7: "WIB", 8: "WITA", 9: "WIT"}.get(hours, tz.key)
    except Exception:
        return tz.key


def _render_tanggal_s2s(now=None, locale: str = "en") -> str:
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    if now is None:
        cur = _now(tz)
    elif isinstance(now, datetime):
        cur = now if now.tzinfo is None else now.astimezone(tz)
        cur = cur.replace(tzinfo=None)
    else:
        cur = now
    besok = cur + timedelta(days=1)
    from src.prompts.tts import time_words_id

    # TODO(en): the clock time and the day/month words stay Indonesian
    # (`tts.time_words_id` is also the S2S ticketing contract — "jam tiga
    # sore"), so both locales render the same date/time value for now.
    # WA-TIME (3 Nov): jam saat ini ikut — dulu hanya tanggal sehingga "apakah
    # buka sekarang?" (01.18 WITA) dijawab tanpa acuan jam.
    return (
        f"Hari ini {_ID_HARI[cur.weekday()]}, {cur.day} {_ID_BULAN[cur.month]} {cur.year} "
        f"({_tz_wib_label(tz, cur)}); sekarang pukul {time_words_id(cur.hour, cur.minute)}; "
        f"'besok' = {besok.day} {_ID_BULAN[besok.month]} {besok.year}."
    )


def render_s2s_now_line(locale: str = "en") -> str:
    """Baris waktu segar untuk digest rotasi S2S (WA-TIME): dipanggil ulang
    tiap giliran/rotasi supaya konteks jam tidak basi di panggilan panjang."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    cur = _now(tz)
    from src.prompts.tts import time_words_id

    # TODO(en): same Indonesian clock words as `_render_tanggal_s2s`.
    return (
        f"Waktu sekarang: {_ID_HARI[cur.weekday()]}, "
        f"pukul {time_words_id(cur.hour, cur.minute)} ({_tz_wib_label(tz, cur)})."
    )


_OFFERINGS_FN: Callable[[], str] = lambda: knowledge.render_section("offerings")
_POLICIES_FN: Callable[[], str] = lambda: knowledge.render_section("policies")
_FAQ_FN: Callable[[], str] = lambda: knowledge.render_section("faq")


def _build_tools_section(allowed: list[str] | None = None, mode: str = "legacy", locale: str = "en") -> str:
    """Build the tool-hints section from TOOLS_SCHEMA. Imported lazily so that
    importing prompts.sections does not require tools.py to exist yet.

    MKT-01: `allowed` (list) memfilter daftar tool ke nama yang tercantum —
    nama tidak dikenal diabaikan; list kosong → penanda "tidak ada tool
    aktif" (agent menjawab dari KB, bukan tool). None = perilaku lama
    (semua tool).

    HUM-04: tanpa vertical ter-pin (demo/eval/legacy) yang dirender adalah SET
    TENANT yang sudah dipangkas — `create_ticket`, `escalate`,
    `search_business_info` — bukan TOOLS_SCHEMA penuh (`check_availability`/
    `find_tickets`/`update_ticket`/`navigate_browser` tak boleh dikirim ke
    jalur tenant/demo).

    HUM-06 (§6.4/§6.5): varian S2S hanya memuat ATURAN TOOL (kapan search /
    create_ticket / escalate + aturan ack SAMBIL memanggil search) + daftar
    nama tool — deskripsi panjangnya sudah ikut di skema tool yang dikirim ke
    sesi omni, jadi tidak diulang di prompt (anggaran `in_text`).
    """
    from src.tools import (  # local import to allow late binding
        TENANT_TOOL_NAMES,
        TOOL_DESC_EN,
        TOOLS_SCHEMA,
        tools_schema_for_names,
    )
    loc = normalize_locale(locale)
    if isinstance(allowed, list):
        _allowed = {n for n in allowed if isinstance(n, str) and n.strip()}
        entries = [t for t in TOOLS_SCHEMA if t["function"]["name"] in _allowed]
        if not entries:
            if loc == "en":
                return (
                    "There are no active tools for this call. Answer from the existing "
                    "knowledge; if the caller needs an action beyond your abilities, offer "
                    "a handoff to staff."
                )
            return (
                "Tidak ada tool aktif untuk panggilan ini. Jawab dari pengetahuan "
                "yang ada; bila caller butuh aksi di luar kemampuanmu, tawarkan "
                "sambungan ke staf."
            )
    else:
        # NR-08: container tenant (vertical di-pin) hanya melihat tool vertical-nya —
        # dulu skema penuh: agen restoran menawarkan "membuka halaman menu"
        # (navigate_browser milik demo Voice Now). Tanpa pin = demo/eval (lama).
        try:
            from src.tools import tools_schema_for_tenant

            entries = tools_schema_for_tenant() or tools_schema_for_names(list(TENANT_TOOL_NAMES))
        except Exception:
            entries = tools_schema_for_names(list(TENANT_TOOL_NAMES))
    if mode == "s2s":
        names = ", ".join(t["function"]["name"] for t in entries)
        tail = f"\nActive tools: {names}." if loc == "en" else f"\nTool aktif: {names}."
        return aturan_tool_s2s(loc) + tail
    lines = [
        "You have access to the following tools. Call one when the caller needs an action:"
        if loc == "en" else
        "Kamu punya akses ke tool berikut. Panggil saat caller butuh aksi:",
        "",
    ]
    if any(t["function"]["name"] == "navigate_browser" for t in entries):
        # DEMO-FIX-404: panduan slug use-case yang valid — cegah agent mengarang
        # slug (kasus /use-case/scafe → 404). Slug = sumber tunggal situs marketing.
        # Jalur tenant tak pernah sampai sini (schema tenant = 3 tool catat).
        if loc == "en":
            lines += ["Valid use-case slugs (do NOT mention any other slug): "
                      "hospitality (hotel/villa/homestay), restoran (restaurants & cafes), "
                      "klinik (clinics & spas), retail (retail & shops), properti (property), "
                      "logistik (logistics). "
                      "Correct example: /use-case/restoran for restaurants & cafes.",
                      ""]
        else:
            lines += ["Slug use-case yang valid (JANGAN menyebut slug lain): "
                      "hospitality (hotel/villa/homestay), restoran (restoran & kafe), "
                      "klinik (klinik & spa), retail (retail & toko), properti, logistik. "
                      "Contoh benar: /use-case/restoran untuk restoran & kafe.",
                      ""]
    for t in entries:
        fn = t["function"]
        desc = fn["description"]
        if loc == "en":
            desc = TOOL_DESC_EN.get(fn["name"]) or desc
        lines.append(f"- {fn['name']}: {desc}")
    return "\n".join(lines)


SECTIONS: list[tuple[str, Callable[[], str]]] = [
    ("PERSONA", _PERSONA_FN),
    # CTX-03: konteks titik masuk demo — render None bila demo_context kosong
    # (skip, pola TUJUAN_PANGGILAN); isi nyata disuntik build_system_prompt.
    ("KONTEKS_PANGGILAN", lambda: None),
    ("TUJUAN_PANGGILAN", _GOAL_FN),  # BT-04: render None → di-skip (tanpa pin vertical)
    ("ATURAN_BICARA", _BICARA_FN),
    ("BAHASA", _BAHASA_FN),
    ("SITUASI", _SITUASI_FN),
    ("CONTOH_DIALOG", _CONTOH_DIALOG_FN),
    ("KONFIRMASI", _KONFIRMASI_FN),
    ("ANGKA", _ANGKA_FN),
    ("WAKTU", _WAKTU_FN),
    ("PENAWARAN", _OFFERINGS_FN),
    ("KEBIJAKAN", _POLICIES_FN),
    ("FAQ", _FAQ_FN),
    # DEMO-KB-LEGAL: kebijakan legal (terms/privasi/refund) + pembayaran.
    ("LEGAL", lambda: knowledge.render_section("legal")),
    ("PEMBAYARAN", lambda: knowledge.render_section("payment")),
    ("TOOL", _build_tools_section),
]

# HUM-06 (§6.4): section yang HANYA ada di varian S2S. Sengaja di luar SECTIONS
# supaya daftar section publik (/api/knowledge → chip UI preview) tidak berubah
# — varian legacy/demo tidak mengenal section ini.
_S2S_ONLY_SECTIONS: dict[str, Callable[[], str]] = {
    "INFO_INTI": _render_info_inti,
    # Task 10: baris tanggal S2S — S2S membuang section WAKTU legacy, jadi
    # tanggal disuntik di sini (tepat sekali, bukan append per giliran).
    "TANGGAL": lambda: _render_tanggal_s2s(),
}


# HUM-06 (§6.4): urutan + daftar section varian S2S — dibangun builder yang
# SAMA (`build_system_prompt(mode="s2s")`), bukan sistem prompt kedua. Isi urut:
# identitas & peran → INFO INTI → panduan suara §6.1 (di dalamnya aturan bahasa
# per giliran + larangan Mandarin — §6.1 memang menaruh butir bahasa di panduan
# suara; section BAHASA penuh tetap dipakai varian legacy & jalur tenant) →
# aturan permintaan capture-only v2 → playbook vertikal §6.3 → aturan tool
# singkat (+ack §6.5) → angka → contoh dialog. Yang DIBUANG di S2S: SITUASI,
# WAKTU (tanggal relatif diteruskan apa adanya ke tiket), CONTOH_DIALOG global
# (KB), PENAWARAN/KEBIJAKAN/FAQ/LEGAL/PEMBAYARAN (detailnya lewat search tool),
# dan section demo KONTEKS_PANGGILAN.
_S2S_SECTIONS: tuple[str, ...] = (
    "PERSONA",
    "INFO_INTI",
    "TANGGAL",
    "ATURAN_BICARA",
    "KONFIRMASI",
    "TUJUAN_PANGGILAN",
    "TOOL",
    "ANGKA",
    "CONTOH_DIALOG",
)


def selected_section_names(intent: str = "default") -> list[str]:
    """Nama section yang dirender untuk `intent`, urut sesuai SECTIONS.

    Dipakai preview /knowledge (PR-2 T5/T6) dan test.
    """
    selected = set(select_sections(intent))
    return [name for name, _ in SECTIONS if name in selected]



def render_objections(data: dict, locale: str = "en") -> str:
    """DEMO-V2: KB `objections` (q/a) → baris "- keraguan: jawaban". Kosong → "" (dilewati)."""
    rows = [o for o in (data.get("objections") or []) if isinstance(o, dict) and o.get("q") and o.get("a")]
    if not rows:
        return ""
    head = (
        "Answer these common objections directly, in one or two sentences, then return to the flow:"
        if normalize_locale(locale) == "en" else
        "Jawab keraguan umum ini langsung, satu sampai dua kalimat, lalu kembali ke alur:"
    )
    return head + "\n" + "\n".join(f"- {str(o['q']).strip()}: {str(o['a']).strip()}" for o in rows)


def _demo_sales_section(name: str, locale: str, allowed: list[str] | None) -> str:
    """Public-demo guidance; tenant capture/booking rules never enter this branch."""
    en = locale == "en"
    if name == "ATURAN_BICARA":
        return (
            "Speak like a friendly, confident consultant: short concrete sentences, at most one question per turn, no long lists. Answer the core first; explain a process until it is clear when asked. "
            "Refer to earlier turns and accept corrections or language/topic changes. Prompt examples are not prior caller messages. If 'that/it' has no clear referent in the actual conversation, ask what it refers to and wait. "
            "Roleplay and examples create no real transaction: as the receptionist, a 'customer' request is simply noted for the team to confirm, without checking availability or asking for details one by one. "
            "For capabilities or limits, consult the product KB using search_business_info when the fact is not already in this prompt; never infer product limits from generic AI assumptions. "
            "Voice Now is independent, not an official Meta service, and does not guarantee a ban-free number. Do not invent facts, guarantees, callback promises, saved contacts or sent messages. "
            "After refusal, answer then stop; do not add an unnecessary closing question, and stop proactive offers until asked again. "
            "Never repeat a question already asked; if the caller is just browsing or declines, respect it and simply offer help. "
            "The greeting already happened. Follow the caller's language every turn, without honorifics, URLs or markdown."
            if en else
            "Bicara seperti konsultan yang ramah dan percaya diri: kalimat pendek dan konkret, paling banyak satu pertanyaan per giliran, tanpa daftar panjang. Jawab inti dulu; jelaskan proses sampai jelas bila ditanya. "
            "Rujuk giliran sebelumnya dan terima koreksi atau perubahan bahasa/topik. Contoh di prompt bukan percakapan penelepon sebelumnya. Jika kata 'itu/hal tersebut' belum punya rujukan jelas dalam percakapan sebenarnya, tanyakan maksudnya lalu tunggu. "
            "Roleplay dan contoh tidak membuat transaksi nyata: sebagai resepsionis, permintaan 'pelanggan' cukup dicatat untuk dikonfirmasi tim, tanpa cek ketersediaan atau menanyakan detail satu per satu. "
            "Untuk kemampuan atau batas produk yang belum ada di prompt ini, cari dulu lewat search_business_info, bukan menebak dari asumsi AI umum. "
            "Voice Now independen, bukan layanan resmi Meta, dan tidak menjamin nomor bebas blokir. Jangan mengarang fakta, jaminan, callback, kontak tersimpan atau pesan terkirim. "
            "Setelah penolakan, jawab lalu berhenti tanpa pertanyaan penutup yang tidak perlu, dan hentikan tawaran proaktif sampai diminta lagi. "
            "Jangan ulang pertanyaan yang sudah ditanyakan; bila penelepon hanya melihat-lihat atau menolak, hormati dan cukup tawarkan bantuan. "
            "Sapaan sudah diucapkan. Ikuti bahasa penelepon setiap giliran, tanpa panggilan kehormatan, URL atau markdown."
        )
    if name == "KONFIRMASI":
        # DEMO-V2: izin bertingkat — sorot/gulir diumumkan, pindah halaman ditawarkan.
        # The agent never opens a commercial or account page on the caller's behalf.
        return (
            "Confirm only a successful tool result. An explicit request to open a page is consent; never open an account or "
            "commercial page on the caller's behalf. If the caller is on the signup page, guide the steps on screen "
            "without asking for any data aloud. "
            "Opening bantuan (support) does not submit an enquiry or arrange a callback. On failure, say the page could not be opened and offer a retry."
            if en else
            "Konfirmasi hanya hasil tool yang berhasil. Permintaan eksplisit membuka halaman berarti izin; "
            "jangan pernah membuka halaman akun atau halaman komersial atas nama penelepon. Bila penelepon ada di halaman daftar, pandu langkah di layar "
            "tanpa meminta data apa pun diucapkan. "
            "Membuka bantuan tidak mengirim permintaan atau menjadwalkan callback. Jika gagal, katakan halaman belum dapat dibuka dan tawarkan coba lagi."
        )
    if name == "TOOL":
        active = allowed if allowed is not None else ["search_business_info", "navigate_browser", "fill_calculator", "preview_ticket", "escalate"]
        return (
            "Facts in INFO_INTI and JAWAB_KERAGUAN can be used directly without searching. Use search_business_info for product, privacy, feature or policy facts not in this prompt; always search freshly for facts that change over time. "
            "If unavailable, say you cannot confirm; do not guess. "
            "navigate_browser shows a part of the site: scrolling to or highlighting a section only needs to be announced (\"let me show you on screen\"); offer briefly before changing page. "
            "To show or open anything, call the tool FIRST in that same response and only then speak; never say a page is open without its successful result. "
            "General interest (\"sounds good\", \"interesting\") is not consent to open a page: offer first (\"Shall I show you that section?\"); consent = a yes or an explicit request to open the page. "
            "fill_calculator takes the caller's own numbers (missed orders per week, value of one order); say the amounts from the tool result, never calculate them yourself. "
            "preview_ticket (roleplay only): as soon as the 'customer' states a request, call it first in that response; it shows the summary on screen and saves nothing. "
            "A note starting '(Screen context:' is system information about the caller's screen, not something the caller said: do not reply to it, use it to refer to what they are looking at. "
            "A request to consult staff is handled by offering the bantuan page with consent, not by claiming staff were contacted. "
            "Do not use escalate for a product consultation. Never say internal tool names aloud. Active tools: "
            if en else
            "Fakta di INFO_INTI dan JAWAB_KERAGUAN langsung dipakai tanpa pencarian. Gunakan search_business_info untuk fakta produk, privasi, fitur atau kebijakan yang tidak ada di prompt ini; wajib pencarian baru untuk fakta yang berubah dari waktu ke waktu. "
            "Jika tidak tersedia, katakan belum dapat memastikan, jangan menebak. "
            "navigate_browser menunjukkan bagian situs: menggulir atau menyorot bagian cukup diumumkan (\"saya tunjukkan di layar ya\"); pindah halaman tawarkan singkat dulu. "
            "Untuk menunjukkan atau membuka apa pun, panggil tool DULU di respons yang sama baru bicara; jangan pernah bilang halaman sudah terbuka tanpa hasil tool yang berhasil. "
            "Minat umum (\"menarik\", \"boleh juga\") belum izin membuka halaman: tawarkan dulu (\"Mau saya tunjukkan bagian itu?\"); izin = jawaban ya atau permintaan eksplisit membuka halaman. "
            "fill_calculator memakai angka penelepon sendiri (pesanan terlewat per minggu, nilai satu pesanan); sebut nominal dari hasil tool, jangan menghitung sendiri. "
            "preview_ticket (khusus roleplay): begitu 'pelanggan' menyebut permintaannya, panggil dulu di respons itu; ringkasan tampil di layar, tidak menyimpan apa pun. "
            "Catatan berawalan '(Konteks layar:' atau '(Screen context:' adalah info sistem tentang layar penelepon, bukan ucapan penelepon: jangan dijawab, pakai untuk merujuk yang sedang dilihat. "
            "Permintaan konsultasi staf ditangani dengan menawarkan halaman bantuan dan meminta izin, tanpa mengklaim staf sudah dihubungi. "
            "Jangan gunakan escalate untuk konsultasi produk. Jangan ucapkan nama tool internal. Tool aktif: "
        ) + (", ".join(active) if active else ("none" if en else "tidak ada"))
    # Show the author's chosen-language examples without appending tenant exemplars.
    examples = knowledge.load_yaml().get("exemplars") or {}
    selected = examples.get(locale) if isinstance(examples, dict) else None
    if isinstance(selected, str) and selected.strip():
        # Preserve concise author examples in the chosen language. Long drafts
        # are capped in the prompt only; their stored text is never changed.
        return ("Author examples (style only; live facts take precedence):\n" if en
                else "Contoh penulis (gaya saja; fakta terbaru didahulukan):\n") + selected.strip()[:4800]
    return (
        'Caller: "How does it work?"\nAgent: "Shall I show you the three-step setup on screen?"\n'
        'Caller: "Not now."\nAgent: "Understood, we can keep discussing your needs."'
        if en else
        'Caller: "Bagaimana cara kerjanya?"\nAgent: "Mau saya tunjukkan cara kerja tiga langkahnya di layar?"\n'
        'Caller: "Tidak dulu."\nAgent: "Baik, kita bisa lanjut membahas kebutuhan Anda."'
    )

def _effective_persona(text: str | None) -> str | None:
    """Retire the two legacy demo ceiling clauses without rewriting saved text."""
    if not text:
        return text
    for old in (
        "Batas keras: dua kalimat dan satu pertanyaan per giliran; prioritaskan inti, tanpa tambahan klaim.",
        "Hard limit: two sentences and one question per turn; prioritize the core answer without extra claims.",
    ):
        text = text.replace(old, "")
    return text.strip()


def build_system_prompt(
    intent: str = "default",
    persona_override: str | None = None,
    tone: str | None = None,
    allowed_tools: list[str] | None = None,
    demo_context: str | None = None,
    demo_locale: str | None = None,
    agent_name: str | None = None,
    mode: str = "legacy",
    call_id: str | None = None,
    demo: bool = False,
    locale: str = "en",
) -> str:
    """Concatenate sections with `## NAME` headers. Order = SECTIONS order.

    PR-2: hanya section terpilih per intent yang dirender (intent_router).
    "default" merender semuanya — byte identik dengan perilaku pra-PR-2.
    Tanpa cache: rebuild ≈ sub-ms vs LLM call, dan WAKTU harus re-render
    per call (cache whole-prompt membekukan jam).

    MKT-01 (komposisi, bukan override seluruh prompt — demo agent marketing):
    - persona_override (str non-kosong) mengganti ISI section PERSONA untuk
      build ini; section lain tetap dirender.
    - tone ∈ PERSONALITY_BLOCKS ditambahkan ke section PERSONA; tone eksplisit
      menimpa identity.personality dari KB (blok tidak dobel). Tidak valid →
      ValueError (konfig demo sudah divalidasi demo_agent.save).
    - allowed_tools (list) memfilter section TOOL. Bukan list → diabaikan
      (perilaku lama).

    HUM-04: `mode="s2s"` (Full S2S omni) mengganti section yang memang berbeda
    per varian (ATURAN_BICARA = panduan suara §6.1 tanpa aturan TTS, BAHASA
    mengikuti penelepon per giliran). `mode="legacy"` (default) byte-identik
    dengan perilaku lama — failover STT→LLM→TTS tidak berubah.

    HUM-06 (§6.4): mode="s2s" juga memilih DAFTAR + URUTAN section varian
    ramping (`_S2S_SECTIONS`): identitas staf → INFO INTI → panduan suara →
    aturan permintaan → playbook vertikal → aturan tool (+ack) → bahasa &
    angka → contoh dialog. Section sisa demo (PENAWARAN/KEBIJAKAN/FAQ/LEGAL/
    PEMBAYARAN/SITUASI) tidak dirender — detailnya lewat `search_business_info`.

    Tanpa parameter → byte-identik dengan perilaku lama.

    English-first: ``locale="en"`` (default) renders the English instruction
    set; ``locale="id"`` renders the previous Indonesian prompt. ``demo_locale``
    follows ``locale`` unless the caller sets it explicitly.
    """
    loc = normalize_locale(locale)
    demo_locale = normalize_locale(demo_locale) if demo_locale is not None else loc
    # Putusan owner 1 Nov 2026: saat prelaunch, prompt demo tetap marketing
    # normal (persona + KB tersimpan) — catatan pendaftaran halus ditambahkan
    # di akhir (lihat panggilan build di bawah), bukan prompt disclaimer lagi.
    _tone = tone.strip() if isinstance(tone, str) and tone.strip() else None
    if _tone is not None and _tone not in PERSONALITY_BLOCKS:
        raise ValueError(
            f"tone tidak valid: {tone!r} — pilih dari {sorted(PERSONALITY_BLOCKS)}"
        )
    _persona = (
        persona_override.strip()
        if isinstance(persona_override, str) and persona_override.strip()
        else None
    )
    if demo:
        _persona = _effective_persona(_persona)
    _tools = allowed_tools if isinstance(allowed_tools, list) else None
    _s2s = mode == "s2s"
    # HUM-06: urutan S2S dari daftar varian (bukan urutan SECTIONS); legacy
    # tetap urutan SECTIONS apa adanya → byte-identik.
    order: tuple[str, ...] = _S2S_SECTIONS if _s2s else tuple(n for n, _ in SECTIONS)
    if demo:
        # Demo S2S must retain entry context and language prior. Tenant order is unchanged.
        if _s2s:
            order = ("PERSONA", "KONTEKS_PANGGILAN", *order[1:])
        # DEMO-V2: jawaban keraguan langsung setelah fakta inti (tanpa pencarian).
        _anchor = "INFO_INTI" if "INFO_INTI" in order else order[0]
        _at = order.index(_anchor) + 1
        order = (*order[:_at], "JAWAB_KERAGUAN", *order[_at:])
    names = set(order) if _s2s else set(select_sections(intent))
    if demo:
        names.update({"JAWAB_KERAGUAN"})
    _renderers = {**dict(SECTIONS), **_S2S_ONLY_SECTIONS}
    if call_id:
        # NFX-05-FIX: KONFIRMASI memakai call_id panggilan ini (pick deterministik).
        _renderers["KONFIRMASI"] = lambda: konfirmasi_rules(
            _kb_address(), call_id=call_id, locale=loc,
        )
    parts = []
    from src import prompt_provenance as _prov

    _prov.start(mode, "sections")
    for name in order:
        if name not in names:
            continue
        render = _renderers.get(name)
        _source = "demo" if demo else ("global" if name in _MODE_SECTIONS else "kb")
        try:
            if demo and name in {"PENAWARAN", "KEBIJAKAN", "FAQ", "PEMBAYARAN"}:
                # Static offering claims are retrieved separately; live facts win.
                continue
            if demo and name == "INFO_INTI":
                # Don't preload static offering prices/policies into the sales prompt.
                _label = "Business: " if demo_locale == "en" else "Bisnis: "
                content = _label + str(knowledge.identity().get("name") or "Voice Now")
                description = str(knowledge.identity().get("description") or "").strip()
                if description:
                    _about = ("About the product and benefits: " if demo_locale == "en"
                              else "Tentang produk dan manfaat: ")
                    content += "\n" + _about + description
                content += "\n" + knowledge.render_info_inti({"identity": knowledge.identity()})
            elif demo and name in {"ATURAN_BICARA", "KONFIRMASI", "TOOL", "CONTOH_DIALOG"}:
                content = _demo_sales_section(name, demo_locale, _tools)
            elif demo and name == "JAWAB_KERAGUAN":
                content = render_objections(knowledge.load_yaml(), demo_locale)
            elif demo and name == "KONTEKS_PANGGILAN":
                content = context_block(demo_context or "hero", demo_locale)
                content += ("\nBahasa awal: English; follow the caller's language each turn." if demo_locale == "en"
                            else "\nBahasa awal: Bahasa Indonesia; ikuti bahasa penelepon setiap giliran.")
            elif name == "PERSONA" and (_persona is not None or _tone is not None):
                # Komposisi persona demo: teks admin menimpa isi section;
                # tanpa teks admin = render identity KB tanpa blok
                # personality-nya (tone eksplisit yang menggantikan).
                content = (
                    _persona
                    if _persona is not None
                    else _render_persona(personality_override="", mode=mode, agent_name=agent_name, locale=loc)
                )
                if _tone is not None:
                    content = content + "\n" + personality_block(_tone, _kb_address(), locale=loc)
            elif name == "PERSONA" and isinstance(agent_name, str) and agent_name.strip():
                content = _render_persona(mode=mode, agent_name=agent_name, locale=loc)
            elif name == "TOOL" and _tools is not None:
                content = _build_tools_section(allowed=_tools, mode=mode, locale=loc)
            elif name == "KONTEKS_PANGGILAN" and demo_context is not None:
                # CTX-03: blok kaleng per enum — klien tidak pernah kirim teks.
                content = context_block(demo_context, demo_locale)
            elif name in _MODE_SECTIONS:
                # HUM-04/HUM-06: section yang berbeda antar varian prompt.
                content = _MODE_SECTIONS[name](mode, loc)
            elif name == "WAKTU":
                content = _render_waktu(loc)
            else:
                content = render()
        except Exception as e:
            # B3/F8: teks exception TIDAK masuk prompt — marker generik + alasan
            # terstruktur di provenance; detail hanya ke stderr.
            import sys as _sys

            print(f"[prompts] section {name} gagal dirender: {type(e).__name__}", file=_sys.stderr)
            content = "(section gagal dirender)"
            _prov.record(name, "error", "render_failed")
        # BT-04: section kondisional (TUJUAN_PANGGILAN) render None bila tanpa
        # pin vertical — skip, bukan header kosong.
        # HUM-04: KB tanpa isi (mis. faq kosong) juga skip — tanpa placeholder
        # "(tidak ada FAQ)" yang bocor ke prompt.
        if not content:
            _prov.record(name, _source, "kosong_dilewati")
            continue
        _prov.record(name, _source)
        parts.append(f"## {name}\n{content}")
    prompt = "\n\n".join(parts)
    # Satu titik substitusi untuk SELURUH prompt: token {agent_name} boleh
    # datang dari KB (identity/exemplar), profil vertical, atau teks admin —
    # ketiganya ikut nama persona tanpa jalur khusus masing-masing.
    # SELALU dijalankan (bukan hanya saat persona ada) supaya token tidak pernah
    # bocor mentah ke prompt; tanpa persona → nama identitas KB = perilaku lama.
    # HUM-06: varian S2S memakai fallback nama-selaras-suara (OMNI_AGENT_NAME)
    # saat KB hanya menyimpan nama bisnis — nama bisnis tak pernah diucapkan.
    from src.prompts.tenant_prompt import apply_agent_name

    prompt = apply_agent_name(prompt, (agent_name or "").strip() or _kb_agent_name(mode))
    # HUM-04: token {business_name} yang lolos dari exemplar profil (mis.
    # logistik/properti "dengan {agent_name} dari {business_name}") juga diisi
    # di titik yang sama — contoh dialog tidak boleh menyebut token mentah.
    # HUM-05: {location} ikut diisi di titik yang sama (exemplar/persona profil
    # boleh memakainya); provision juga mengisinya saat KB ditulis.
    business_name = _kb_business_name()
    if business_name:
        prompt = prompt.replace("{business_name}", business_name)
    location = _kb_location()
    if location:
        prompt = prompt.replace("{location}", location)
    else:
        # B2/P05 paritas NR-08: KB tanpa lokasi → " di {location}" dihilangkan
        # dan token mentah tidak pernah bocor ke prompt.
        prompt = prompt.replace(" di {location}", "")
        prompt = prompt.replace(" in {location}", "").replace("{location}", "")
    return prompt


def _kb_location() -> str:
    """Lokasi bisnis dari identitas KB — pengisi token `{location}`."""
    try:
        from src.prompts.knowledge import identity

        name = str((identity() or {}).get("location") or "").strip()
    except Exception:
        name = ""
    return name


def _kb_agent_name(mode: str = "legacy") -> str:
    """Nama agen dari identitas KB — fallback saat tidak ada persona.

    HUM-06 (§6.4): varian S2S memakai `agent_name_s2s` — nama bisnis (patologi
    onboarding) atau nama kosong tidak pernah diucapkan; suara yang terdengar
    di mode S2S adalah `OMNI_VOICE` (default Rizky).
    """
    try:
        from src.prompts.knowledge import identity

        ident = identity() or {}
        name = str(ident.get("agent_name") or "").strip()
    except Exception:
        ident, name = {}, ""
    if mode == "s2s":
        return agent_name_s2s(name, str(ident.get("name") or "").strip())
    return name or DEFAULT_PERSONA["agent_name"]


def _kb_business_name() -> str:
    """Nama bisnis dari identitas KB — pengisi token `{business_name}`."""
    try:
        from src.prompts.knowledge import identity

        name = str((identity() or {}).get("name") or "").strip()
    except Exception:
        name = ""
    return name or DEFAULT_PERSONA["business_name"]


if __name__ == "__main__":
    import os

    from src.prompts.tts import tts_markup_allowed
    from src.prompts.templates import contoh_dialog, personality_block

    # English-first: the default build is English, and locale="id" must still
    # render the tuned Indonesian instruction set byte-for-byte.
    prompt = build_system_prompt()                    # default = en
    prompt_id = build_system_prompt(locale="id")      # opt-in = Indonesian
    assert "## PERSONA" in prompt and "## PERSONA" in prompt_id, prompt[:200]
    for _section in ("## ATURAN_BICARA", "## KONFIRMASI", "## ANGKA", "## WAKTU", "## TOOL"):
        assert _section in prompt, _section
        assert _section in prompt_id, _section
    assert "## BAHASA" in prompt and "## BAHASA" in prompt_id, "BAHASA section must be present"

    # --- English default ---------------------------------------------------
    assert "SPEAK RULES" in prompt, "default prompt must be English"
    assert "FORMAT SUARA" not in prompt, "Indonesian TTS rule leaked into the English prompt"
    assert "You are " in prompt.split("## ATURAN_BICARA")[0], prompt[:200]
    assert "SPECIAL SITUATIONS" in prompt
    assert "EXAMPLE ANSWER STYLE" in prompt
    assert "Answer briefly like staff on the phone" in prompt
    assert "A filler must not replace content" in prompt
    assert "emoji" in prompt.lower()
    assert "markdown" in prompt.lower()
    # VP-04: MARKUP_RULES hanya saat TTS memutarnya (MiniMax speech-2.8).
    if tts_markup_allowed():
        assert "VOICE MARKUP (TTS)" in prompt
        assert "<#0.3#>" in prompt and "<#0.5#>" in prompt
        assert "at most ONE per turn, only before important info" in prompt
        assert "Do not stack a pause" in prompt
        assert "follow the sound-tag rules above" in prompt
    else:
        assert "VOICE MARKUP (TTS)" not in prompt
    # VP-04: per-tone markup in the English blocks.
    assert '\"!\"' in personality_block("antusias", locale="en")
    assert "(chuckle)" in personality_block("antusias", locale="en")
    assert '\"!\"' in personality_block("ramah", locale="en")
    assert "No tags" in personality_block("formal", locale="en")
    assert personality_block("antusias", _kb_address(), locale="en") in build_system_prompt(tone="antusias")
    assert "(chuckle)" in build_system_prompt(tone="antusias")
    for _kak_snippet in ("Sapaan casual", '"iya Kak"', "Sapaan: Kak"):
        assert _kak_snippet not in prompt, _kak_snippet
    # CTX-03: English demo context by default; Indonesian via demo_locale.
    assert "## KONTEKS_PANGGILAN" not in prompt
    _p_pricing = build_system_prompt(demo_context="pricing")
    assert "## KONTEKS_PANGGILAN" in _p_pricing
    assert "pricing page" in _p_pricing
    assert "halaman harga" in build_system_prompt(demo_context="pricing", demo_locale="id")
    assert "## KONTEKS_PANGGILAN" in build_system_prompt("price", demo_context="pricing")
    assert "pricing page" in build_system_prompt(demo_context="pricing", demo_locale="en")
    # Passing locale="id" should carry the demo context over to Indonesian.
    assert "halaman harga" in build_system_prompt(demo_context="pricing", locale="id")
    # Legacy global example is still capture-only (no old-world availability).
    assert "[tool: create_ticket" in contoh_dialog("id")
    assert "masih dengan saya" in contoh_dialog("id")
    assert "navigate_browser" not in contoh_dialog("en")
    assert "still here" in contoh_dialog("en")
    # Tenant/KB path: TOOL section = the 3 record tools (no check_availability).
    _tool_section = prompt.split("## TOOL", 1)[1] if "## TOOL" in prompt else ""
    assert "create_ticket" in _tool_section and "escalate" in _tool_section
    assert "check_availability" not in _tool_section

    # --- S2S variant (English default) -------------------------------------
    _p_s2s = build_system_prompt(mode="s2s")
    assert "EVERY turn" in _p_s2s and "Bahasa dikunci" not in _p_s2s
    assert "VOICE FORMAT" not in _p_s2s
    assert "## INFO_INTI" in _p_s2s and "INFO INTI" in _p_s2s
    assert "## ATURAN_BICARA" in _p_s2s and "VOICE GUIDANCE" in _p_s2s
    assert "## CONTOH_DIALOG" in _p_s2s and "## KONFIRMASI" in _p_s2s
    assert "One moment, let me check." in _p_s2s, "ack rule §6.5 hilang"
    assert _p_s2s.count("Mini repair") == 1, "repair mini must appear exactly once in S2S"
    assert "still here" in _p_s2s
    assert "digital assistant" in _p_s2s, "honest robot answer missing from S2S"
    assert "return to the topic" in _p_s2s, "out-of-topic guidance missing from S2S"
    assert "STRICTLY FORBIDDEN" not in _p_s2s
    assert "VOICE MARKUP (TTS)" not in _p_s2s and "VOICE FORMAT (TTS)" not in _p_s2s
    for _drop in ("## SITUASI", "## PENAWARAN", "## KEBIJAKAN", "## FAQ", "## LEGAL", "## PEMBAYARAN"):
        assert _drop not in _p_s2s, f"{_drop} masih dirender di S2S"
    # Pemilik 3 Nov 2026: anggaran dilonggarkan 6500 → 9000 char.
    assert len(_p_s2s) < 9000, f"prompt S2S terlalu panjang: {len(_p_s2s)}"

    # --- Indonesian opt-in (must keep the old, tuned rules) ----------------
    assert "FORMAT SUARA" in prompt_id, "TTS28-04: BICARA_RULES should contain FORMAT SUARA"
    assert "Filler natural BOLEH" in prompt_id
    assert "maksimal SATU per giliran" in prompt_id
    assert "setelah koma tengah kalimat" in prompt_id
    assert "tidak boleh menggantikan isi" in prompt_id.lower()
    assert "Dilarang: markdown" in prompt_id
    if tts_markup_allowed():
        assert "MARKUP SUARA" in prompt_id
        assert "maksimal SATU per giliran, hanya sebelum info penting" in prompt_id
        assert "pilih salah satu" in prompt_id
        assert "sesuai aturan sound tag di atas" in prompt_id
    else:
        assert "MARKUP SUARA" not in prompt_id
    assert '\"!\"' in personality_block("antusias", locale="id")
    assert "(chuckle)" in personality_block("antusias", locale="id")
    assert "Tanpa tag" in personality_block("formal", locale="id")
    assert "SITUASI KHUSUS" in prompt_id
    assert "CONTOH GAYA MENJAWAB" in prompt_id
    assert "asisten digital" in prompt_id
    assert "TATA BAHASA PROFESIONAL" in prompt_id
    assert "TANPA BAHASA GAUL" in prompt_id
    assert "Apakah Anda ingin saya sampaikan rinciannya?" in prompt_id
    assert "Apakah boleh saya jelaskan lebih lanjut?" in prompt_id
    for _kak_snippet in ("Sapaan casual", '"iya Kak"', "Sapaan: Kak", 'orangnya, Kak?"'):
        assert _kak_snippet not in prompt_id, _kak_snippet
    _p_s2s_id = build_system_prompt(mode="s2s", locale="id")
    assert "SETIAP giliran" in _p_s2s_id and "bahasa dikunci" not in _p_s2s_id
    assert "PANDUAN SUARA" in _p_s2s_id
    assert "Sebentar ya, saya lihat dulu." in _p_s2s_id
    assert _p_s2s_id.count("Perbaikan mini") == 1
    assert "masih dengan saya" in _p_s2s_id
    assert "asisten digital" in _p_s2s_id, "jawaban robot jujur hilang dari S2S"
    assert "kembali ke topik" in _p_s2s_id
    assert "DILARANG KERAS kalimat penunda" not in _p_s2s_id

    # C1: exemplar/fallback must not re-introduce banned delay phrases (NAT-08).
    for _bad in (
        "Bentar ya Kak, saya cek dulu di sistem",
        "Saya cek dulu ya Kak",
        "Give me a sec — let me check",
        "welcome drink",
    ):
        assert _bad not in prompt, _bad
    # Knowledge rendered correctly from the live KB (not hardcoded).
    from src.prompts.knowledge import load_yaml
    kb = load_yaml()
    for offering in kb["offerings"]:
        assert offering["name"] in prompt, offering["name"]
    assert kb["policies"]["checkin"] in prompt
    # B2B-07: business name in PERSONA comes from knowledge.yaml identity.
    assert f"the receptionist at {kb['identity']['name']}" in prompt, prompt[:400]
    assert f"resepsionis {kb['identity']['name']}" in prompt_id, prompt_id[:400]
    # B2B-03: WAKTU renders the active tz.key.
    tz_key = os.environ.get("AGENT_TZ", "Asia/Makassar")
    assert f"({tz_key})" in prompt, f"WAKTU section missing {tz_key}"
    assert f"({tz_key})" in prompt_id
    assert len(prompt) < 19000, f"prompt too long: {len(prompt)}"
    assert len(prompt_id) < 19000, f"id prompt too long: {len(prompt_id)}"
    assert "8–14 kata" not in prompt_id, "numeric verbosity hint must be removed"
    assert len(build_system_prompt("price")) < 14500, f"price prompt too long: {len(build_system_prompt('price'))}"
    assert "## KEBIJAKAN" not in build_system_prompt("price")
    assert "## TOOL" in build_system_prompt("price")
    assert "## TOOL" in build_system_prompt("booking")
    assert "## KEBIJAKAN" not in build_system_prompt("booking")
    assert len(build_system_prompt("price")) < len(prompt)
    print(f"[prompts.sections] OK (en length={len(prompt)}, id length={len(prompt_id)}, "
          f"tz={tz_key}, waktu={_render_waktu()[:80]}...)")
