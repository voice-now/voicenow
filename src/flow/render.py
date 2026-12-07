"""Renderer instruksi agen dari alur terbit (D-19, K19, K22, D-A).

Satu renderer. Panel "Instruksi untuk agen" di web memanggil endpoint pratinjau
yang memakai fungsi ini, jadi yang dilihat pemilik adalah keluaran backend, bukan
salinan di frontend.

Pemilik tidak menulis prompt: instruksi disusun dari kebutuhan, data, tindak
lanjut, dan jalur bawaan. Gaya section mengikuti konvensi prompt repo ini
(`## JUDUL` lalu baris berawalan `- `), dan substitusi token HUM-05 tetap
dilakukan pemanggil (`apply_agent_name`).
"""
from __future__ import annotations

from typing import Any

from src.flow.schema import (
    CATALOG,
    LOCKED_RULES,
    normalize_flow,
)

ACTION_TEXT = {
    "capture": "catat sebagai permintaan. Tim yang mengonfirmasi.",
    "handoff": "teruskan ke staf dan sampaikan bahwa staf menghubungi lewat WhatsApp.",
    "link": "kirim tautan lewat WhatsApp: ",
    "answer": "jawab dari data bisnis tanpa mencatat.",
}

_DEFAULT_GREETING = "Halo, terima kasih sudah menghubungi {business}. Ada yang bisa saya bantu?"


def _hours_label(hours: dict[str, Any] | None, zone: str = "") -> str:
    if not isinstance(hours, dict) or not hours:
        return "belum diisi"
    if hours.get("mode") == "24":
        return "buka 24 jam"
    open_, close = hours.get("open"), hours.get("close")
    if not open_ or not close:
        return "belum diisi"
    return f"{open_} sampai {close}{(' ' + zone) if zone else ''}"


def ask_text(field: dict[str, Any]) -> str:
    """Kalimat tanya satu data; pemilik boleh mengosongkannya."""
    ask = str(field.get("ask") or "").strip()
    if ask:
        return ask
    return f"Boleh sebutkan {str(field.get('label') or 'itu').lower()}?"


def greeting_of(tenant: dict[str, Any] | None, persona_name: str = "agen") -> str:
    """Sapaan yang benar-benar diucapkan (satu sumber untuk Atur agen, Alur, Uji)."""
    tenant = tenant if isinstance(tenant, dict) else {}
    own = str(tenant.get("greeting") or "").strip()
    if own:
        return own
    business = str(tenant.get("name") or "kami").strip() or "kami"
    return _DEFAULT_GREETING.format(business=business).replace("Halo", "Halo", 1)


def _field_line(field: dict[str, Any]) -> str:
    label = str(field.get("label") or "").strip() or str(field.get("key") or "")
    parts = [f'"{ask_text(field)}"']
    if field.get("type") == "choice":
        options = [o for o in (field.get("options") or []) if str(o).strip()]
        parts.append(f"pilihan: {', '.join(options)}")
    if field.get("type") == "number" and field.get("max") is not None:
        parts.append(f"bila lebih dari {int(field['max'])} teruskan ke staf, jangan tanya sisanya")
    if field.get("type") == "yesno":
        parts.append("jawaban ya atau tidak")
    if field.get("type") == "date":
        parts.append("tanggal; sebut relatif seperti besok atau lusa apa adanya")
    if field.get("type") == "time":
        parts.append("jam; sebut dengan kata, misalnya jam tujuh malam")
    if field.get("unit"):
        parts.append(f"satuan {field['unit']}")
    kind = "wajib" if field.get("req") else "tidak wajib, tanyakan paling banyak sekali setelah data wajib"
    return f"- {label} ({kind}): " + "; ".join(parts) + "."


def render_flow_sections(
    flow: dict[str, Any] | None,
    *,
    tenant: dict[str, Any] | None = None,
    persona_name: str = "agen",
    vertical_label: str = "bisnis",
    automations: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Section prompt dari alur. [] bila alur kosong (perilaku lama dipertahankan)."""
    if not isinstance(flow, dict):
        return []
    doc = normalize_flow(flow)
    tenant = tenant if isinstance(tenant, dict) else {}
    automations = automations or []
    on = [n for n in doc["needs"] if n.get("on")]
    rules = doc["rules"]
    business = str(tenant.get("name") or "").strip() or "bisnis ini"
    greeting = greeting_of({**tenant, "greeting": tenant.get("greeting")}, persona_name)

    out: list[str] = []

    header = [
        "## ALUR_AGEN",
        f"- Anda {persona_name}, asisten suara {business} ({vertical_label}).",
        "- Ikuti alur di bawah. Pemilik mengatur apa yang ditanyakan dan apa tindak lanjutnya;",
        "  kalimat Anda sendiri boleh bervariasi asalkan tetap satu pertanyaan per giliran.",
    ]
    out.append("\n".join(header))

    steps = [
        "## LANGKAH_PANGGILAN",
        f'1. Menyapa: "{greeting}"',
        "2. Mengenali kebutuhan: dengarkan, lalu pilih satu kebutuhan di bawah yang paling cocok.",
        "3. Menanyakan data: tanyakan data yang belum disebut, satu per giliran, ikut urutan.",
        "4. Menindaklanjuti: lakukan tindak lanjut kebutuhan itu, lalu tanyakan apakah ada hal lain.",
        "5. Setelah panggilan: tutup dengan sopan. Jangan menjanjikan ketersediaan, stok, atau harga.",
    ]
    # Kalimat penutup milik tenant (migrasi `workflow.closing`) menggantikan
    # contoh bawaan, bukan ditambahkan di sampingnya.
    closing = doc.get("closing")
    if isinstance(closing, str) and closing.strip():
        steps[-1] = f'5. Setelah panggilan: tutup dengan kalimat ini — "{closing.strip()}"'
    out.append("\n".join(steps))

    if on:
        lines = ["## KEBUTUHAN"]
        for need in on:
            name = need["name"] or "Kebutuhan tanpa nama"
            lines.append(f"### {name}")
            when = [w for w in need["when"] if w]
            if when:
                lines.append("- Dipakai bila pelanggan menyebut: " + ", ".join(f'"{w}"' for w in when) + ".")
            req = [f for f in need["fields"] if f.get("req")]
            opt = [f for f in need["fields"] if not f.get("req")]
            if req:
                lines.append("- Data wajib, tanyakan satu per giliran sesuai urutan:")
                lines.extend(_field_line(f) for f in req)
            else:
                lines.append("- Tidak ada data wajib: catat permintaan dari ucapan pelanggan apa adanya.")
            if opt:
                lines.append("- Data tidak wajib, tanyakan paling banyak sekali setelah data wajib:")
                lines.extend(_field_line(f) for f in opt)
            action = need["action"] if need["action"] in ACTION_TEXT else "capture"
            line = f"- Tindak lanjut: {ACTION_TEXT[action]}"
            if action == "link":
                line += need["link"] or "(tautan belum diisi, sampaikan tim mengirim menyusul)"
            lines.append(line)
            wf = next((w for w in automations if w.get("id") == need.get("automation")), None)
            if wf:
                wf_name = str(wf.get("name") or "otomasi")
                lines.append(
                    f'- Setelah tindak lanjut, otomasi "{wf_name}" berjalan'
                    + ("" if wf.get("status") == "active" else " (masih draf, jadi belum berjalan)")
                    + "."
                )
        out.append("\n".join(lines))
    else:
        out.append(
            "## KEBUTUHAN\n- Belum ada kebutuhan aktif. Jawab dari data bisnis saja, "
            "dan catat pertanyaan yang belum bisa dijawab."
        )

    rules_lines = ["## DATA_WAJIB"]
    if doc.get("legacy_nr16"):
        rules_lines.append(
            "- Aturan lama mencatat segera tanpa bertanya. Untuk kebutuhan yang punya data wajib,"
        )
        rules_lines.append("  aturan D-A di bawah yang berlaku.")
    rules_lines.extend([
        "- Tanyakan satu data per giliran, sesuai urutan data wajib kebutuhan itu.",
        "- Tanyakan setiap data paling banyak satu kali per panggilan. Bila jawabannya tidak terbaca,",
        "  catat apa adanya, tandai perlu klarifikasi, dan jangan bertanya ulang.",
        "- Data tidak wajib ditanyakan paling banyak sekali, setelah semua data wajib.",
        "- Pencatatan permintaan tidak boleh ditolak karena data kurang atau formatnya tidak cocok.",
        "  Kalau create_ticket menolak isian, catat apa adanya dan lanjut; jangan bertanya ulang.",
        "- Bila pelanggan menolak menjawab, ingin cepat selesai, atau minta bicara dengan orang,",
        "  berhenti bertanya dan tindak lanjuti dengan data yang ada.",
        "- Bila satu data melewati batas yang diizinkan, teruskan ke staf dan hentikan pertanyaan sisanya.",
    ])
    out.append("\n".join(rules_lines))

    after = [
        "## LUAR_JAM",
        "- Sampaikan jam buka. Jangan mencatat permintaan."
        if rules["afterHours"] == "info"
        else "- Tetap catat permintaan dan sampaikan bahwa tim membalas saat buka.",
    ]
    out.append("\n".join(after))

    handoff = ["## JALUR_BAWAAN"]
    if rules.get("faq", True):
        handoff.append(
            "- Pertanyaan umum: jawab dari data bisnis. Bila jawabannya tidak ada, katakan terus"
            " terang dan tawarkan dicatatkan untuk tim."
        )
    handoff.append(
        "- Minta bicara dengan orang: catat namanya dan teruskan ke staf. Jangan menahan pelanggan."
    )
    if rules["silence"]:
        handoff.append("- Pelanggan diam: tanyakan sekali apakah masih di sana, lalu tutup dengan sopan.")
    if rules["spam"]:
        handoff.append("- Panggilan penawaran produk, pinjaman, atau investasi: tutup dengan sopan, jangan dicatat.")
    # "Jika tidak yakin" (migrasi rules.unsure / workflow.fallback): satu perilaku,
    # bukan dua tombol berbeda di dua tempat.
    if rules.get("unsure") == "reask":
        handoff.append(
            "- Bila tidak yakin memahami permintaan: minta ulang sekali dengan kalimat singkat,"
            " lalu teruskan ke staf bila masih tidak jelas."
        )
    else:
        handoff.append(
            "- Bila tidak yakin memahami permintaan: tawarkan bicara dengan staf dan teruskan."
        )
    out.append("\n".join(handoff))

    batas = [
        "## BATASAN_TETAP",
        "- Jangan memastikan ketersediaan, stok, atau harga yang tidak ada di data bisnis."
        " Tim yang mengonfirmasi.",
        "- Jangan pernah meminta nomor kartu, kode OTP, atau kata sandi.",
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
) -> str:
    """Instruksi lengkap sebagai teks, untuk panel pratinjau dan test prompt."""
    tenant = dict(tenant or {})
    if hours is not None:
        tenant["hours"] = hours
    if services is not None:
        tenant["services"] = services
    sections = [
        "# Konteks",
        f"Anda {persona_name}, asisten suara {tenant.get('name') or 'bisnis ini'} "
        f"({vertical_label}). Tugas utama: {_template_goal(flow)}.",
        "",
        "# Data bisnis",
        f"Jam layanan: {_hours_label(tenant.get('hours'), str(tenant.get('zone') or ''))}.",
        f"Layanan: {', '.join(services or tenant.get('services') or []) or 'belum diisi'}.",
        f"Dokumen: {len(tenant.get('docs') or [])} berkas.",
        "",
        "# Gaya bicara",
        "Satu pertanyaan per giliran. Kalimat pendek. Ikuti bahasa pelanggan. "
        "Sebut angka dan harga dengan kata.",
    ]
    return "\n".join(sections + [""] + ["\n\n".join(render_flow_sections(
        flow,
        tenant=tenant,
        persona_name=persona_name,
        vertical_label=vertical_label,
        automations=automations,
    ))])


def _template_goal(flow: dict[str, Any] | None) -> str:
    doc = normalize_flow(flow)
    for entry in CATALOG["agentTemplates"]:
        if entry["id"] == doc["template"]:
            return str(entry.get("goal") or "")
    return str(CATALOG["agentTemplates"][-1].get("goal") or "")


def flow_prompt_sections(
    agent_config: dict[str, Any] | None,
    workflow_config: dict[str, Any] | None,
    *,
    tenant: dict[str, Any] | None = None,
    persona_name: str = "agen",
    vertical_label: str = "bisnis",
    automations: list[dict[str, Any]] | None = None,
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
    )
