"""Normalisation, need templates and the agent-flow builders.

Part of :mod:`src.flow.schema`; see its package docstring.
"""
from __future__ import annotations

from typing import Any

from .catalog import ACTIONS, CATALOG, DEFAULT_RULES, FIELD_TYPES, FLOW_VERSION, TEMPLATES

# ------------------------------------------------------------ normalisasi ----


def _need_id(lib: str, index: int) -> str:
    return f"n_{lib}_{index + 1}" if lib else f"n_{index + 1}"


def normalize_field(raw: dict[str, Any]) -> dict[str, Any]:
    out = {
        "key": str(raw.get("key") or "").strip(),
        "label": str(raw.get("label") or "").strip(),
        "type": raw.get("type") if raw.get("type") in FIELD_TYPES else "text",
        "req": bool(raw.get("req")),
        "ask": str(raw.get("ask") or "").strip(),
    }
    if raw.get("unit"):
        out["unit"] = str(raw["unit"])
    if raw.get("sample"):
        out["sample"] = str(raw["sample"])
    if raw.get("max") is not None:
        try:
            out["max"] = float(raw["max"])
        except (TypeError, ValueError):
            pass
    if raw.get("options"):
        out["options"] = [str(o) for o in raw["options"] if str(o).strip()]
    return out


def normalize_need(raw: dict[str, Any], index: int = 0) -> dict[str, Any]:
    lib = str(raw.get("lib") or "").strip()
    action = raw.get("action") if raw.get("action") in ACTIONS else "capture"
    fields = [normalize_field(f) for f in (raw.get("fields") or []) if isinstance(f, dict)]
    return {
        "id": str(raw.get("id") or "").strip() or _need_id(lib, index),
        "lib": lib,
        "on": bool(raw.get("on", True)),
        "name": str(raw.get("name") or "").strip(),
        "when": [str(w).strip() for w in (raw.get("when") or []) if str(w).strip()],
        # Kalimat contoh utuh (dari katalog) dipakai layar Uji agen sebagai saran.
        **({"sample": str(raw["sample"]).strip()} if str(raw.get("sample") or "").strip() else {}),
        "fields": fields,
        "action": action,
        "link": str(raw.get("link") or "").strip(),
        "automation": str(raw.get("automation") or "").strip(),
    }


def normalize_rules(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    after = src.get("afterHours")
    unsure = src.get("unsure")
    return {
        "afterHours": after if after in ("capture", "info") else DEFAULT_RULES["afterHours"],
        "silence": bool(src.get("silence", DEFAULT_RULES["silence"])),
        "spam": bool(src.get("spam", DEFAULT_RULES["spam"])),
        # Jalur "Pertanyaan umum" dan perilaku saat agen tidak yakin: hasil migrasi
        # `intents.faq` dan `rules.unsure`/`workflow.fallback` (D-19 §4).
        "faq": bool(src.get("faq", DEFAULT_RULES["faq"])),
        "unsure": unsure if unsure in ("escalate", "reask") else DEFAULT_RULES["unsure"],
    }


def normalize_flow(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Bentuk kanonik dari dokumen apa pun. Tidak memvalidasi; dipakai sebelum validasi."""
    src = raw if isinstance(raw, dict) else {}
    template = src.get("template") if src.get("template") in TEMPLATES else "blank"
    needs = [
        normalize_need(n, i)
        for i, n in enumerate(src.get("needs") or [])
        if isinstance(n, dict)
    ]
    out = {
        "version": FLOW_VERSION,
        "template": template,
        "needs": needs,
        "rules": normalize_rules(src.get("rules")),
    }
    closing = src.get("closing")
    if isinstance(closing, str) and closing.strip():
        out["closing"] = closing.strip()[:300]
    if src.get("legacy_nr16"):
        out["legacy_nr16"] = True
    return out


def need_from_library(lib: str, index: int = 0) -> dict[str, Any]:
    """Kebutuhan siap pakai dari pustaka katalog."""
    entry = CATALOG["needLibrary"].get(lib)
    if not entry:
        raise KeyError(f"unknown need library: {lib}")
    # `automation` di katalog adalah id *template otomasi*, bukan id baris. Ia tidak
    # boleh ikut ke alur; `link_automations` yang menyambungkannya setelah onboarding
    # memasang otomasi dan mendapat uuid baris.
    base = {k: v for k, v in entry.items() if k != "automation"}
    return normalize_need({"lib": lib, **base}, index)


# --------------------------------------------------- template agen & jalur --


def template_entry(template_id: str) -> dict[str, Any]:
    for t in CATALOG["agentTemplates"]:
        if t["id"] == template_id:
            return t
    return CATALOG["agentTemplates"][-1]


def template_libs(template_id: str, vertical: str) -> list[str]:
    """Lib kebutuhan yang dipasang template untuk satu jenis bisnis."""
    t = template_entry(template_id)
    if "primary" in t:
        libs = list((t.get("primary") or {}).get(vertical) or []) + list(t.get("always") or [])
    elif "needs" in t and isinstance(t["needs"], dict):
        needs = t["needs"]
        libs = list(needs.get("base") or []) + list(needs.get(vertical) or []) + list(
            t.get("always") or []
        )
    else:
        libs = list(t.get("needs") or [])
        if t.get("primaryFirst"):
            primary = template_entry("receptionist").get("primary") or {}
            libs += list(primary.get(vertical) or [])[:1]
    seen: list[str] = []
    for lib in libs:
        if lib and lib not in seen:
            seen.append(lib)
    return seen


def template_automations(template_id: str, vertical: str,
                         flow: dict[str, Any] | None = None) -> list[str]:
    """Id template otomasi yang dipasang bersama satu template agen.

    Selain otomasi bawaan template, otomasi yang dirujuk kebutuhan pustaka ikut
    dipasang (mis. Acara privat menunjuk "Kirim info lanjutan"), sama seperti
    prototipe. Tanpa ini, tahap 5 alur menyebut otomasi yang tidak pernah ada.
    """
    t = template_entry(template_id)
    ids = list(t.get("automations") or [])
    if vertical in (t.get("dated") or []):
        ids += list(t.get("automationsDated") or [])
    source = flow if isinstance(flow, dict) else build_flow(template_id, vertical)
    for need in source.get("needs") or []:
        tpl = automation_lib(str(need.get("lib") or ""))
        if tpl and tpl not in ids:
            ids.append(tpl)
    return ids


def build_flow(template_id: str, vertical: str) -> dict[str, Any]:
    """Alur awal dari template agen + jenis bisnis (dipakai onboarding)."""
    libs = template_libs(template_id, vertical)
    needs = [need_from_library(lib, i) for i, lib in enumerate(libs)]
    return {
        "version": FLOW_VERSION,
        "template": template_entry(template_id)["id"],
        "needs": needs,
        "rules": dict(DEFAULT_RULES),
    }


def automation_lib(lib: str) -> str:
    """Id template otomasi yang dipasang bersama satu kebutuhan pustaka, atau ""."""
    return str(CATALOG["needLibrary"].get(lib, {}).get("automation") or "")


def link_automations(flow: dict[str, Any], template_to_row: dict[str, str]) -> dict[str, Any]:
    """Sambungkan kebutuhan ke otomasi yang benar-benar terpasang (id baris).

    `build_flow` sengaja tidak mengisi `automation`: id otomasi baru diketahui
    setelah onboarding memasangnya (tabel `automations` memakai uuid). Pemanggil
    memberi peta `template_id otomasi -> id baris`.
    """
    doc = normalize_flow(flow)
    for need in doc["needs"]:
        lib = need["lib"]
        if lib and not need["automation"]:
            tpl = automation_lib(lib)
            if tpl and tpl in template_to_row:
                need["automation"] = template_to_row[tpl]
    return doc


def coerce_flow(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """Normalisasi + daftar galat untuk nilai yang tidak sah di dokumen mentah.

    `normalize_flow` memaafkan nilai asing (supaya draf lama tetap terbaca).
    Untuk PATCH, nilai asing yang dikirim pemilik harus ditolak, bukan diam-diam
    diganti — kalau tidak, template "salah" akan tersimpan sebagai "blank" dan
    pemilik mengira pengaturannya berlaku.
    """
    errors: list[str] = []
    src = raw if isinstance(raw, dict) else {}
    if not isinstance(raw, dict):
        errors.append("flow must be an object")
    raw_template = src.get("template")
    if raw_template is not None and raw_template not in TEMPLATES:
        errors.append(f"unknown template {raw_template!r}")
    raw_needs = src.get("needs")
    if raw_needs is not None and not isinstance(raw_needs, list):
        errors.append("needs must be a list")
    raw_rules = src.get("rules")
    if raw_rules is not None and not isinstance(raw_rules, dict):
        errors.append("rules must be an object")
    elif isinstance(raw_rules, dict):
        after = raw_rules.get("afterHours")
        if after is not None and after not in ("capture", "info"):
            errors.append(f"rules.afterHours {after!r} must be capture or info")
        unsure = raw_rules.get("unsure")
        if unsure is not None and unsure not in ("escalate", "reask"):
            errors.append(f"rules.unsure {unsure!r} must be escalate or reask")
    seen_ids: set[str] = set()
    for i, need in enumerate(raw_needs or []):
        if not isinstance(need, dict):
            errors.append(f"needs[{i}] must be an object")
            continue
        need_id = str(need.get("id") or "")
        if need_id and need_id in seen_ids:
            errors.append(f"duplicate need id {need_id!r}")
        seen_ids.add(need_id)
        action = need.get("action")
        if action is not None and action not in ACTIONS:
            errors.append(f"unknown needs[{i}].action {action!r}")
        fields = need.get("fields")
        if fields is not None and not isinstance(fields, list):
            errors.append(f"needs[{i}].fields must be a list")
            continue
        keys: set[str] = set()
        for j, fld in enumerate(fields or []):
            if not isinstance(fld, dict):
                errors.append(f"needs[{i}].fields[{j}] must be an object")
                continue
            ftype = fld.get("type")
            if ftype is not None and ftype not in FIELD_TYPES:
                errors.append(f"unknown needs[{i}].fields[{j}].type {ftype!r}")
            key = str(fld.get("key") or "")
            if key and key in keys:
                errors.append(f"needs[{i}] has two fields with key {key!r}")
            keys.add(key)
    return normalize_flow(src), errors
