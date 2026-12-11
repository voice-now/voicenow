"""
Tool instructions and the compact S2S tool schema.

Produces the S2S copy of the tool schema (shortened descriptions, internal
parameters dropped). Inputs that change output: the incoming tool list and the
``locale``.

"""

from __future__ import annotations

from src.prompts.blocks.speech import aturan_tool_s2s
from src.prompts.locales import localized as _localized
from src.prompts.locales import normalize_locale, normalize_locale as _locale
# §6.4: deskripsi tool yang dikirim ke omni dipadatkan ≤ 2 kalimat (satu
# kalimat di varian S2S; aturan lengkap ada di prompt ATURAN TOOL). Dipakai
# hanya jalur S2S (TOOLS_SCHEMA tetap sumber untuk legacy/demo/chat).
TOOL_DESC_S2S: dict[str, dict[str, str]] = {
    "create_ticket": {
        "id": (
            "Catat permintaan penelepon untuk diteruskan ke tim. "
            "JANGAN mengecek atau menjanjikan ketersediaan."
        ),
        "en": (
            "Record the caller's request to pass to the team. "
            "DO NOT check or promise availability."
        ),
    },
    "escalate": {
        "id": "Catat agar staf menghubungi penelepon kembali.",
        "en": "Record it so staff call the caller back.",
    },
    "search_business_info": {
        "id": "Cari detail yang tidak ada di prompt (harga, jadwal, kebijakan, FAQ).",
        "en": "Look up details that are not in the prompt (prices, schedules, policies, FAQ).",
    },
}

# Parameter internal yang tak perlu diisi model (default di implementasi tool):
# `escalate.vertical` diabaikan (profil ter-pin yang menentukan), `top_k`/
# `max_chars` di-clamp di _search_business_info.
TOOL_PARAM_DROP_S2S: dict[str, tuple[str, ...]] = {
    "escalate": ("vertical",),
    "search_business_info": ("top_k", "max_chars"),
}


def tool_desc_s2s(name: str, locale: str = "en") -> str | None:
    """Short description for ``name``, or ``None`` when the tool has no override."""
    table = TOOL_DESC_S2S.get(name)
    return _localized(table, locale) if table else None


def compact_tools_for_s2s(tools: list[dict] | None, locale: str = "en") -> list[dict] | None:
    """Salinan skema tool untuk sesi S2S: deskripsi dipadatkan (§6.4 ≤ 2
    kalimat) + parameter internal dibuang + deskripsi per-field dihapus —
    hemat token `in_text` tanpa mengurangi tool/field yang tersedia (field-nya
    dijelaskan prompt ATURAN TOOL + contoh dialog). `tools` None → None."""
    if not tools:
        return tools
    loc = _locale(locale)
    out: list[dict] = []
    for t in tools:
        fn = t.get("function") if isinstance(t, dict) else None
        if not isinstance(fn, dict):
            out.append(t)
            continue
        name = str(fn.get("name") or "")
        desc = tool_desc_s2s(name, loc) or fn.get("description") or ""
        params = fn.get("parameters")
        drop = TOOL_PARAM_DROP_S2S.get(name) or ()
        if isinstance(params, dict) and isinstance(params.get("properties"), dict):
            props = {
                k: {kk: vv for kk, vv in v.items() if kk != "description"}
                for k, v in params["properties"].items()
                if k not in drop and isinstance(v, dict)
            }
            params = {**params, "properties": props}
            req = params.get("required")
            if isinstance(req, list):
                params = {**params, "required": [r for r in req if r not in drop]}
        new_fn = {**fn, "description": desc}
        if isinstance(params, dict):
            new_fn["parameters"] = params
        out.append({**t, "function": new_fn})
    return out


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
        tools_schema_for_names,
    )
    loc = normalize_locale(locale)
    if isinstance(allowed, list):
        _allowed = {n for n in allowed if isinstance(n, str) and n.strip()}
        entries = tools_schema_for_names(list(_allowed), locale=loc)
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

            entries = tools_schema_for_tenant(loc) or tools_schema_for_names(
                list(TENANT_TOOL_NAMES), locale=loc)
        except Exception:
            entries = tools_schema_for_names(list(TENANT_TOOL_NAMES), locale=loc)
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
