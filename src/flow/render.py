"""Renderer instruksi agen dari alur terbit (D-19, K19, K22, D-A).

Satu renderer. Panel "Instruksi untuk agen" di web memanggil endpoint pratinjau
yang memakai fungsi ini, jadi yang dilihat pemilik adalah keluaran backend, bukan
salinan di frontend.

Pemilik tidak menulis prompt: instruksi disusun dari kebutuhan, data, tindak
lanjut, dan jalur bawaan. Gaya section mengikuti konvensi prompt repo ini
(`## JUDUL` lalu baris berawalan `- `), dan substitusi token HUM-05 tetap
dilakukan pemanggil (`apply_agent_name`).

English-first: every function takes ``locale`` (default ``en``; Indonesian stays
behind ``locale="id"`` with the tuned text byte-identical). The ``## SECTION``
names are internal markers shared by both locales — like
``## SUMBER_INFORMASI_BISNIS`` in the system prompt — so only the body is
translated. Callers that render for a tenant pass the tenant's language.
"""
from __future__ import annotations

from typing import Any

from src.flow.schema import (
    CATALOG,
    LOCKED_RULES,
    normalize_flow,
)
from src.prompts.locales import normalize_locale

_ACTION_TEXT: dict[str, dict[str, str]] = {
    "id": {
        "capture": "catat sebagai permintaan. Tim yang mengonfirmasi.",
        "handoff": "teruskan ke staf dan sampaikan bahwa staf menghubungi lewat WhatsApp.",
        "link": "kirim tautan lewat WhatsApp: ",
        "answer": "jawab dari data bisnis tanpa mencatat.",
    },
    "en": {
        "capture": "record it as a request. The team confirms it.",
        "handoff": "pass it to staff and say that staff will contact the caller on WhatsApp.",
        "link": "send the link on WhatsApp: ",
        "answer": "answer from the business data without recording anything.",
    },
}

# Indonesian action table kept as a module constant for import compatibility.
ACTION_TEXT = _ACTION_TEXT["id"]

_DEFAULT_GREETING: dict[str, str] = {
    "id": "Halo, terima kasih sudah menghubungi {business}. Ada yang bisa saya bantu?",
    "en": "Hello, thank you for contacting {business}. How can I help you?",
}


def _hours_label(hours: dict[str, Any] | None, zone: str = "", locale: str = "en") -> str:
    loc = normalize_locale(locale)
    if not isinstance(hours, dict) or not hours:
        return "belum diisi" if loc == "id" else "not filled in"
    if hours.get("mode") == "24":
        return "buka 24 jam" if loc == "id" else "open 24 hours"
    open_, close = hours.get("open"), hours.get("close")
    if not open_ or not close:
        return "belum diisi" if loc == "id" else "not filled in"
    joiner = "sampai" if loc == "id" else "to"
    return f"{open_} {joiner} {close}{(' ' + zone) if zone else ''}"


def ask_text(field: dict[str, Any], locale: str = "en") -> str:
    """Kalimat tanya satu data; pemilik boleh mengosongkannya.

    The stored ``ask`` is owner content and is used verbatim in both locales;
    only the generated fallback follows ``locale``.
    """
    ask = str(field.get("ask") or "").strip()
    if ask:
        return ask
    label = str(field.get("label") or ("itu" if normalize_locale(locale) == "id" else "that")).lower()
    if normalize_locale(locale) == "id":
        return f"Boleh sebutkan {label}?"
    return f"Could you tell me the {label}?"


def greeting_of(
    tenant: dict[str, Any] | None, persona_name: str = "agen", locale: str | None = None,
) -> str:
    """Sapaan yang benar-benar diucapkan (satu sumber untuk Atur agen, Alur, Uji).

    Without an explicit ``locale`` the tenant's own ``language`` decides
    (``agent_config.language``, which the published config carries), then
    English. A stored greeting is owner content and is always used as-is.
    """
    tenant = tenant if isinstance(tenant, dict) else {}
    own = str(tenant.get("greeting") or "").strip()
    if own:
        return own
    loc = normalize_locale(locale if locale is not None else tenant.get("language"))
    business = str(tenant.get("name") or ("kami" if loc == "id" else "us")).strip() or (
        "kami" if loc == "id" else "us"
    )
    return _DEFAULT_GREETING[loc].format(business=business)


def _field_line(field: dict[str, Any], loc: str) -> str:
    label = str(field.get("label") or "").strip() or str(field.get("key") or "")
    parts = [f'"{ask_text(field, loc)}"']
    if field.get("type") == "choice":
        options = [o for o in (field.get("options") or []) if str(o).strip()]
        joiner = "pilihan" if loc == "id" else "options"
        parts.append(f"{joiner}: {', '.join(options)}")
    if field.get("type") == "number" and field.get("max") is not None:
        parts.append(
            f"bila lebih dari {int(field['max'])} teruskan ke staf, jangan tanya sisanya"
            if loc == "id"
            else f"if more than {int(field['max'])} pass it to staff, do not ask the rest"
        )
    if field.get("type") == "yesno":
        parts.append("jawaban ya atau tidak" if loc == "id" else "answer yes or no")
    if field.get("type") == "date":
        parts.append(
            "tanggal; sebut relatif seperti besok atau lusa apa adanya"
            if loc == "id"
            else "date; say relative dates such as tomorrow or the day after as spoken"
        )
    if field.get("type") == "time":
        parts.append(
            "jam; sebut dengan kata, misalnya jam tujuh malam"
            if loc == "id"
            else "time; say it in words, for example seven in the evening"
        )
    if field.get("unit"):
        parts.append(f"satuan {field['unit']}" if loc == "id" else f"unit {field['unit']}")
    kind = (
        ("wajib" if field.get("req") else "tidak wajib, tanyakan paling banyak sekali setelah data wajib")
        if loc == "id"
        else ("required" if field.get("req") else "optional, ask at most once after the required data")
    )
    return f"- {label} ({kind}): " + "; ".join(parts) + "."


def render_flow_sections(
    flow: dict[str, Any] | None,
    *,
    tenant: dict[str, Any] | None = None,
    persona_name: str = "agen",
    vertical_label: str = "bisnis",
    automations: list[dict[str, Any]] | None = None,
    locale: str = "en",
) -> list[str]:
    """Section prompt dari alur. [] bila alur kosong (perilaku lama dipertahankan)."""
    if not isinstance(flow, dict):
        return []
    loc = normalize_locale(locale)
    doc = normalize_flow(flow)
    tenant = tenant if isinstance(tenant, dict) else {}
    automations = automations or []
    on = [n for n in doc["needs"] if n.get("on")]
    rules = doc["rules"]
    business = str(tenant.get("name") or "").strip() or ("bisnis ini" if loc == "id" else "this business")
    greeting = greeting_of({**tenant, "greeting": tenant.get("greeting")}, persona_name, loc)
    action_text = _ACTION_TEXT[loc]

    out: list[str] = []

    header = [
        "## ALUR_AGEN",
        f"- Anda {persona_name}, asisten suara {business} ({vertical_label})."
        if loc == "id"
        else f"- You are {persona_name}, the voice assistant for {business} ({vertical_label}).",
        "- Ikuti alur di bawah. Pemilik mengatur apa yang ditanyakan dan apa tindak lanjutnya;"
        if loc == "id"
        else "- Follow the flow below. The owner sets what is asked and what the follow-up is;",
        "  kalimat Anda sendiri boleh bervariasi asalkan tetap satu pertanyaan per giliran."
        if loc == "id"
        else "  your own wording may vary as long as it stays one question per turn.",
    ]
    out.append("\n".join(header))

    steps = [
        "## LANGKAH_PANGGILAN",
        f'1. Menyapa: "{greeting}"' if loc == "id" else f'1. Greet: "{greeting}"',
        "2. Mengenali kebutuhan: dengarkan, lalu pilih satu kebutuhan di bawah yang paling cocok."
        if loc == "id"
        else "2. Recognise the need: listen, then pick the one need below that fits best.",
        "3. Menanyakan data: tanyakan data yang belum disebut, satu per giliran, ikut urutan."
        if loc == "id"
        else "3. Ask for data: ask for data not yet mentioned, one per turn, in order.",
        "4. Menindaklanjuti: lakukan tindak lanjut kebutuhan itu, lalu tanyakan apakah ada hal lain."
        if loc == "id"
        else "4. Follow up: carry out that need's follow-up, then ask if there is anything else.",
        "5. Setelah panggilan: tutup dengan sopan. Jangan menjanjikan ketersediaan, stok, atau harga."
        if loc == "id"
        else "5. After the call: close politely. Never promise availability, stock, or prices.",
    ]
    # Kalimat penutup milik tenant (migrasi `workflow.closing`) menggantikan
    # contoh bawaan, bukan ditambahkan di sampingnya.
    closing = doc.get("closing")
    if isinstance(closing, str) and closing.strip():
        steps[-1] = (
            f'5. Setelah panggilan: tutup dengan kalimat ini — "{closing.strip()}"'
            if loc == "id"
            else f'5. After the call: close with this sentence — "{closing.strip()}"'
        )
    out.append("\n".join(steps))

    if on:
        lines = ["## KEBUTUHAN"]
        for need in on:
            name = need["name"] or ("Kebutuhan tanpa nama" if loc == "id" else "Unnamed need")
            lines.append(f"### {name}")
            when = [w for w in need["when"] if w]
            if when:
                intro = "- Dipakai bila pelanggan menyebut: " if loc == "id" else "- Used when the customer mentions: "
                lines.append(intro + ", ".join(f'"{w}"' for w in when) + ".")
            req = [f for f in need["fields"] if f.get("req")]
            opt = [f for f in need["fields"] if not f.get("req")]
            if req:
                lines.append(
                    "- Data wajib, tanyakan satu per giliran sesuai urutan:"
                    if loc == "id"
                    else "- Required data, ask one per turn in order:"
                )
                lines.extend(_field_line(f, loc) for f in req)
            else:
                lines.append(
                    "- Tidak ada data wajib: catat permintaan dari ucapan pelanggan apa adanya."
                    if loc == "id"
                    else "- No required data: record the request from what the caller says."
                )
            if opt:
                lines.append(
                    "- Data tidak wajib, tanyakan paling banyak sekali setelah data wajib:"
                    if loc == "id"
                    else "- Optional data, ask at most once after the required data:"
                )
                lines.extend(_field_line(f, loc) for f in opt)
            action = need["action"] if need["action"] in action_text else "capture"
            line = (
                f"- Tindak lanjut: {action_text[action]}"
                if loc == "id"
                else f"- Follow-up: {action_text[action]}"
            )
            if action == "link":
                line += need["link"] or (
                    "(tautan belum diisi, sampaikan tim mengirim menyusul)"
                    if loc == "id"
                    else "(link not filled in yet, say the team will send it later)"
                )
            lines.append(line)
            wf = next((w for w in automations if w.get("id") == need.get("automation")), None)
            if wf:
                wf_name = str(wf.get("name") or ("otomasi" if loc == "id" else "automation"))
                if loc == "id":
                    lines.append(
                        f'- Setelah tindak lanjut, otomasi "{wf_name}" berjalan'
                        + ("" if wf.get("status") == "active" else " (masih draf, jadi belum berjalan)")
                        + "."
                    )
                else:
                    lines.append(
                        f'- After the follow-up, the automation "{wf_name}" runs'
                        + ("" if wf.get("status") == "active" else " (still a draft, so it does not run yet)")
                        + "."
                    )
        out.append("\n".join(lines))
    else:
        out.append(
            "## KEBUTUHAN\n- Belum ada kebutuhan aktif. Jawab dari data bisnis saja, "
            "dan catat pertanyaan yang belum bisa dijawab."
            if loc == "id"
            else "## KEBUTUHAN\n- No active needs yet. Answer from the business data only, "
            "and note questions you cannot answer."
        )

    rules_lines = ["## DATA_WAJIB"]
    if doc.get("legacy_nr16"):
        if loc == "id":
            rules_lines.append(
                "- Aturan lama mencatat segera tanpa bertanya. Untuk kebutuhan yang punya data wajib,"
            )
            rules_lines.append("  aturan D-A di bawah yang berlaku.")
        else:
            rules_lines.append(
                "- The legacy rule records immediately without asking. For needs that have required data,"
            )
            rules_lines.append("  the D-A rule below applies.")
    rules_lines.extend(
        [
            "- Tanyakan satu data per giliran, sesuai urutan data wajib kebutuhan itu.",
            "- Tanyakan setiap data paling banyak satu kali per panggilan. Bila jawabannya tidak terbaca,",
            "  catat apa adanya, tandai perlu klarifikasi, dan jangan bertanya ulang.",
            "- Data tidak wajib ditanyakan paling banyak sekali, setelah semua data wajib.",
            "- Pencatatan permintaan tidak boleh ditolak karena data kurang atau formatnya tidak cocok.",
            "  Kalau create_ticket menolak isian, catat apa adanya dan lanjut; jangan bertanya ulang.",
            "- Bila pelanggan menolak menjawab, ingin cepat selesai, atau minta bicara dengan orang,",
            "  berhenti bertanya dan tindak lanjuti dengan data yang ada.",
            "- Bila satu data melewati batas yang diizinkan, teruskan ke staf dan hentikan pertanyaan sisanya.",
        ]
        if loc == "id"
        else [
            "- Ask for one piece of data per turn, in the order of that need's required data.",
            "- Ask for each piece of data at most once per call. If the answer cannot be understood,",
            "  record it as heard, mark it for clarification, and do not ask again.",
            "- Optional data is asked at most once, after all required data.",
            "- A request must not be refused because data is missing or badly formatted.",
            "  If create_ticket rejects the input, record it as heard and continue; do not ask again.",
            "- If the caller declines to answer, wants to finish quickly, or asks to speak to a person,",
            "  stop asking and follow up with the data you have.",
            "- If one piece of data exceeds the allowed limit, pass it to staff and stop the remaining questions.",
        ]
    )
    out.append("\n".join(rules_lines))

    if rules["afterHours"] == "info":
        after_line = (
            "- Sampaikan jam buka. Jangan mencatat permintaan."
            if loc == "id"
            else "- Say the opening hours. Do not record the request."
        )
    else:
        after_line = (
            "- Tetap catat permintaan dan sampaikan bahwa tim membalas saat buka."
            if loc == "id"
            else "- Still record the request and say the team replies when open."
        )
    out.append("\n".join(["## LUAR_JAM", after_line]))

    handoff = ["## JALUR_BAWAAN"]
    if rules.get("faq", True):
        handoff.append(
            "- Pertanyaan umum: jawab dari data bisnis. Bila jawabannya tidak ada, katakan terus"
            " terang dan tawarkan dicatatkan untuk tim."
            if loc == "id"
            else "- General questions: answer from the business data. If the answer is not there,"
            " say so plainly and offer to note it for the team."
        )
    handoff.append(
        "- Minta bicara dengan orang: catat namanya dan teruskan ke staf. Jangan menahan pelanggan."
        if loc == "id"
        else "- Ask to speak to a person: record their name and pass it to staff."
        " Do not keep the caller waiting."
    )
    if rules["silence"]:
        handoff.append(
            "- Pelanggan diam: tanyakan sekali apakah masih di sana, lalu tutup dengan sopan."
            if loc == "id"
            else "- Caller silent: ask once whether they are still there, then close politely."
        )
    if rules["spam"]:
        handoff.append(
            "- Panggilan penawaran produk, pinjaman, atau investasi: tutup dengan sopan, jangan dicatat."
            if loc == "id"
            else "- Product, loan, or investment sales calls: close politely, do not record them."
        )
    # "Jika tidak yakin" (migrasi rules.unsure / workflow.fallback): satu perilaku,
    # bukan dua tombol berbeda di dua tempat.
    if rules.get("unsure") == "reask":
        handoff.append(
            "- Bila tidak yakin memahami permintaan: minta ulang sekali dengan kalimat singkat,"
            " lalu teruskan ke staf bila masih tidak jelas."
            if loc == "id"
            else "- If you are unsure you understood the request: ask once more in a short sentence,"
            " then pass it to staff if it is still unclear."
        )
    else:
        handoff.append(
            "- Bila tidak yakin memahami permintaan: tawarkan bicara dengan staf dan teruskan."
            if loc == "id"
            else "- If you are unsure you understood the request: offer to speak to staff and pass it over."
        )
    out.append("\n".join(handoff))

    if loc == "id":
        batas = [
            "## BATASAN_TETAP",
            "- Jangan memastikan ketersediaan, stok, atau harga yang tidak ada di data bisnis."
            " Tim yang mengonfirmasi.",
            "- Jangan pernah meminta nomor kartu, kode OTP, atau kata sandi.",
        ]
    else:
        batas = [
            "## BATASAN_TETAP",
            "- Never confirm availability, stock, or a price that is not in the business data."
            " The team confirms it.",
            "- Never ask for card numbers, OTP codes, or passwords.",
        ]
    out.append("\n".join(batas))

    _ = LOCKED_RULES  # batasan terkunci selalu dirender di atas; tidak bisa dimatikan
    return out


def render_instructions(
    flow: dict[str, Any] | None,
    *,
    tenant: dict[str, Any] | None = None,
    persona_name: str = "agen",
    vertical_label: str = "bisnis",
    automations: list[dict[str, Any]] | None = None,
    hours: dict[str, Any] | None = None,
    services: list[str] | None = None,
    locale: str = "en",
) -> str:
    """Instruksi lengkap sebagai teks, untuk panel pratinjau dan test prompt."""
    loc = normalize_locale(locale)
    tenant = dict(tenant or {})
    if hours is not None:
        tenant["hours"] = hours
    if services is not None:
        tenant["services"] = services
    business = tenant.get("name") or ("bisnis ini" if loc == "id" else "this business")
    empty = "belum diisi" if loc == "id" else "not filled in"
    documents = len(tenant.get("docs") or [])
    if loc == "id":
        sections = [
            "# Konteks",
            f"Anda {persona_name}, asisten suara {business} "
            f"({vertical_label}). Tugas utama: {_template_goal(flow, loc)}.",
            "",
            "# Data bisnis",
            f"Jam layanan: {_hours_label(tenant.get('hours'), str(tenant.get('zone') or ''), loc)}.",
            f"Layanan: {', '.join(services or tenant.get('services') or []) or empty}.",
            f"Dokumen: {documents} berkas.",
            "",
            "# Gaya bicara",
            "Satu pertanyaan per giliran. Kalimat pendek. Ikuti bahasa pelanggan. "
            "Sebut angka dan harga dengan kata.",
        ]
    else:
        sections = [
            "# Context",
            f"You are {persona_name}, the voice assistant for {business} "
            f"({vertical_label}). Main task: {_template_goal(flow, loc)}.",
            "",
            "# Business data",
            f"Service hours: {_hours_label(tenant.get('hours'), str(tenant.get('zone') or ''), loc)}.",
            f"Services: {', '.join(services or tenant.get('services') or []) or empty}.",
            f"Documents: {documents} file(s).",
            "",
            "# Speaking style",
            "One question per turn. Short sentences. Follow the customer's language. "
            "Say numbers and prices in words.",
        ]
    return "\n".join(sections + [""] + ["\n\n".join(render_flow_sections(
        flow,
        tenant=tenant,
        persona_name=persona_name,
        vertical_label=vertical_label,
        automations=automations,
        locale=loc,
    ))])


def _template_goal(flow: dict[str, Any] | None, locale: str = "en") -> str:
    doc = normalize_flow(flow)
    key = "goal_en" if normalize_locale(locale) == "en" else "goal"
    for entry in CATALOG["agentTemplates"]:
        if entry["id"] == doc["template"]:
            return str(entry.get(key) or entry.get("goal") or "")
    return str(CATALOG["agentTemplates"][-1].get(key) or CATALOG["agentTemplates"][-1].get("goal") or "")


def flow_prompt_sections(
    agent_config: dict[str, Any] | None,
    workflow_config: dict[str, Any] | None,
    *,
    tenant: dict[str, Any] | None = None,
    persona_name: str = "agen",
    vertical_label: str = "bisnis",
    automations: list[dict[str, Any]] | None = None,
    locale: str = "en",
) -> list[str]:
    """Section alur untuk prompt tenant; [] bila tenant belum punya alur.

    Membaca alur terbit (`agent_config.flow`) lalu jatuh ke migrasi bentuk lama.
    """
    from src.flow.schema import flow_from_tenant

    flow, _migrated = flow_from_tenant(agent_config, workflow_config)
    if not flow.get("needs"):
        return []
    return render_flow_sections(
        flow,
        tenant=tenant,
        persona_name=persona_name,
        vertical_label=vertical_label,
        automations=automations,
        locale=locale,
    )
