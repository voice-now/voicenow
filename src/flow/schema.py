"""Agent flow (D-19) — validator, normalizer, and legacy-shape migration.

Single source of shape: ``shared/agent-flow.schema.json``. This module reads that
file directly (no build step) with a small validator for the JSON Schema subset
in use. The TypeScript types in ``web/lib/flow/schema.ts`` are kept equal by
``web/tests/flow-schema-parity.test.mjs``.

No network and no I/O beyond reading the schema files; safe to call from the
voice pipeline.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
_SHARED = _ROOT / "shared"


def _load(name: str) -> dict[str, Any]:
    with open(_SHARED / name, encoding="utf-8") as fh:
        return json.load(fh)


FLOW_SCHEMA: dict[str, Any] = _load("agent-flow.schema.json")
AUTOMATION_SCHEMA: dict[str, Any] = _load("automation.schema.json")
CATALOG: dict[str, Any] = _load("flow-catalog.json")

DEFAULT_RULES: dict[str, Any] = dict(CATALOG["defaultRules"])
LOCKED_RULES: tuple[str, ...] = tuple(
    r["id"] for r in CATALOG["rules"] if r["kind"] == "locked"
)
FIELD_TYPES: tuple[str, ...] = tuple(f["id"] for f in CATALOG["fieldTypes"])
ACTIONS: tuple[str, ...] = tuple(a["id"] for a in CATALOG["actions"])
TEMPLATES: tuple[str, ...] = tuple(t["id"] for t in CATALOG["agentTemplates"])
TRIGGER_TYPES: tuple[str, ...] = tuple(CATALOG["triggers"].keys())
STEP_TYPES: tuple[str, ...] = tuple(CATALOG["stepTypes"].keys())
FLOW_VERSION = 1


class SchemaError(ValueError):
    """The document does not satisfy the schema."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# --------------------------------------------------------------- validator --


def _type_ok(value: Any, want: str) -> bool:
    if want == "object":
        return isinstance(value, dict)
    if want == "array":
        return isinstance(value, list)
    if want == "string":
        return isinstance(value, str)
    if want == "boolean":
        return isinstance(value, bool)
    if want == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if want == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if want == "null":
        return value is None
    return True


def _resolve(ref: str, root: dict[str, Any]) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise SchemaError([f"unsupported $ref: {ref}"])
    node: Any = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def _validate(value: Any, schema: dict[str, Any], root: dict[str, Any], path: str,
              errors: list[str]) -> None:
    if "$ref" in schema:
        _validate(value, _resolve(schema["$ref"], root), root, path, errors)
        return
    want = schema.get("type")
    if want is not None:
        kinds = want if isinstance(want, list) else [want]
        if not any(_type_ok(value, k) for k in kinds):
            errors.append(f"{path or '$'}: expected {want}, got {type(value).__name__}")
            return
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path or '$'}: value {value!r} is not one of {schema['enum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: at least {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: at most {schema['maxLength']} characters")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: at most {schema['maximum']}")
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: at most {schema['maxItems']} items")
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: at least {schema['minItems']} items")
        item_schema = schema.get("items")
        if item_schema:
            for i, item in enumerate(value):
                _validate(item, item_schema, root, f"{path}[{i}]", errors)
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                errors.append(f"{path or '$'}: missing required key {key!r}")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                _validate(item, props[key], root, f"{path}.{key}" if path else key, errors)
            elif extra is False:
                errors.append(f"{path or '$'}: unknown key {key!r}")
            elif isinstance(extra, dict):
                _validate(item, extra, root, f"{path}.{key}", errors)


def validate_document(doc: Any, schema: dict[str, Any]) -> list[str]:
    """Daftar pesan galat; [] berarti dokumen sah."""
    errors: list[str] = []
    _validate(doc, schema, schema, "", errors)
    return errors


def validate_flow(doc: Any) -> list[str]:
    return validate_document(doc, FLOW_SCHEMA)


def validate_automation(doc: Any) -> list[str]:
    return validate_document(doc, AUTOMATION_SCHEMA)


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


# ---------------------------------------------------------- migrasi lama ----


# `intents.faq` / `intents.escalation` TIDAK lagi memetakan ke kebutuhan pustaka:
# keduanya mengatur jalur bawaan (D-19 §4.2), bukan kebutuhan pencatatan.
# Hanya `intents.reservation` yang menentukan apakah kebutuhan pencatatan aktif.
_INTENT_RESERVATION_LIBS = ("reservasi", "acara", "villa", "jemput", "janji", "pesanan", "survei", "hubungi")

# Template lama memakai nama vertikal (docs/17 §5.4): restoran|villa|klinik|retail|kustom.
# Bentuk baru memakai template agen, jadi nama lama dipetakan ke template + vertikal.
_LEGACY_TEMPLATE = {
    "restoran": ("receptionist", "restaurant"),
    "villa": ("receptionist", "villa"),
    "klinik": ("receptionist", "clinic"),
    "retail": ("receptionist", "retail"),
    "kustom": ("blank", ""),
}

#: Bagian lama yang sengaja tidak dipetakan, beserta alasannya (dipakai laporan
#: backfill supaya pemilik tahu apa yang hilang sebelum menekan Terbitkan).
LEGACY_UNMAPPED = {
    "workflow.auto_routing": "capture never re-confirms (NR-16); this rule no longer applies",
    "workflow.timeout_seconds": "the answer timeout is set by the pipeline, not per tenant",
}


def _legacy_collect(rules_old: dict[str, Any]) -> dict[str, Any]:
    collect = rules_old.get("collect")
    return collect if isinstance(collect, dict) else {}


def _legacy_unsure(workflow: dict[str, Any], rules_old: dict[str, Any]) -> str | None:
    """`rules.unsure` (escalate|reask) atau `workflow.fallback` (offer_staff|retry).

    Dua tempat lama menyimpan hal yang sama; `rules.unsure` menang karena lebih
    spesifik, `fallback` jadi cadangan.
    """
    unsure = rules_old.get("unsure")
    if unsure in ("escalate", "reask"):
        return unsure
    fallback = workflow.get("fallback")
    if fallback == "offer_staff":
        return "escalate"
    if fallback == "retry":
        return "reask"
    return None


def migrate_legacy(
    agent_config: dict[str, Any] | None,
    workflow_config: dict[str, Any] | None,
    *,
    vertical: str = "",
) -> dict[str, Any]:
    """Bentuk lama (`workflow_config.intents`, `rules.*`) → alur baru.

    Peta lengkap dan alasannya ada di docs/29-agent-flow-and-automation.md §3.3;
    setiap baris punya tes di tests/test_flow_migrate_legacy.py.

    Fungsi murni: tidak menyentuh jaringan atau disk. Kunci lama tidak dihapus;
    pemanggil yang menyimpan hasilnya. Tenant tanpa alur memakai template
    `blank` supaya agen berperilaku sama seperti sebelumnya (jawab dari
    Pengetahuan) sampai pemilik memasang template.
    """
    agent = agent_config if isinstance(agent_config, dict) else {}
    workflow = workflow_config if isinstance(workflow_config, dict) else {}

    raw_template = str(workflow.get("template") or "").strip()
    if raw_template in _LEGACY_TEMPLATE:
        template, legacy_vertical = _LEGACY_TEMPLATE[raw_template]
        vertical = vertical or legacy_vertical
    elif raw_template in TEMPLATES:
        template = raw_template
    else:
        template = "blank"

    needs: list[dict[str, Any]] = []
    if template != "blank":
        needs = build_flow(template, vertical)["needs"]

    intents = workflow.get("intents") if isinstance(workflow.get("intents"), dict) else {}
    rules_old = agent.get("rules") if isinstance(agent.get("rules"), dict) else {}

    # intents.reservation = false → kebutuhan pencatatan dimatikan (FAQ/handoff
    # tetap ada karena keduanya jalur bawaan, bukan kebutuhan).
    if intents.get("reservation") is False:
        for need in needs:
            if need["lib"] in _INTENT_RESERVATION_LIBS:
                need["on"] = False

    # intents.escalation = false → kebutuhan yang meneruskan ke staf berubah jadi
    # mencatat saja. Jalur "Minta bicara dengan orang" tetap terkunci (tidak bisa
    # dimatikan produk), jadi yang berubah hanya tindak lanjutnya.
    if intents.get("escalation") is False:
        for need in needs:
            if need.get("action") == "handoff":
                need["action"] = "capture"

    # rules.collect.{name,pax} = false → data itu tidak lagi ditanyakan.
    collect = _legacy_collect(rules_old)
    if collect:
        drop = set()
        if collect.get("name") is False:
            drop.add("nama")
        if collect.get("pax") is False:
            drop.add("jumlah")
        if drop:
            for need in needs:
                need["fields"] = [f for f in need.get("fields") or [] if f.get("key") not in drop]

    after_old = rules_old.get("after_hours")
    rules = {
        "afterHours": "info" if after_old == "info_only" else DEFAULT_RULES["afterHours"],
        "silence": DEFAULT_RULES["silence"],
        "spam": DEFAULT_RULES["spam"],
        "faq": intents.get("faq") is not False,
        "unsure": _legacy_unsure(workflow, rules_old) or DEFAULT_RULES["unsure"],
    }

    flow: dict[str, Any] = {
        "version": FLOW_VERSION,
        "template": template,
        "needs": needs,
        "rules": rules,
    }
    closing = workflow.get("closing")
    if isinstance(closing, str) and closing.strip():
        flow["closing"] = closing.strip()

    if rules_old.get("collect") == "immediate":
        # NR-16: bentuk lama mencatat segera tanpa bertanya. D-A mengubahnya hanya
        # untuk kebutuhan yang punya data wajib; penanda ini menjaga jejak asalnya.
        flow["legacy_nr16"] = True
    return normalize_flow(flow)


def legacy_unmapped(agent_config: dict[str, Any] | None,
                    workflow_config: dict[str, Any] | None) -> list[dict[str, str]]:
    """Bagian bentuk lama yang tidak ikut menjadi alur (untuk laporan backfill)."""
    agent = agent_config if isinstance(agent_config, dict) else {}
    workflow = workflow_config if isinstance(workflow_config, dict) else {}
    out: list[dict[str, str]] = []
    for key, reason in LEGACY_UNMAPPED.items():
        section, field_name = key.split(".", 1)
        source = workflow if section == "workflow" else agent
        if isinstance(source, dict) and source.get(field_name) not in (None, ""):
            out.append({"key": key, "reason": reason})
    known = set(_LEGACY_TEMPLATE) | set(TEMPLATES) | {""}
    template = str(workflow.get("template") or "").strip()
    if template not in known:
        out.append({"key": f"workflow.template={template}", "reason": "unknown legacy business type"})
    return out


def flow_from_tenant(agent_config: dict[str, Any] | None,
                     workflow_config: dict[str, Any] | None,
                     *, vertical: str = "") -> tuple[dict[str, Any], bool]:
    """Alur terbit milik tenant dan penanda apakah ia hasil migrasi.

    Urutan: `agent_config.flow` (bentuk baru) → migrasi bentuk lama.
    """
    agent = agent_config if isinstance(agent_config, dict) else {}
    stored = agent.get("flow")
    if isinstance(stored, dict) and stored.get("needs") is not None:
        return normalize_flow(stored), False
    return migrate_legacy(agent, workflow_config, vertical=vertical), True


def default_flow_for_vertical(vertical: str) -> dict[str, Any]:
    return build_flow("receptionist", vertical or "")
