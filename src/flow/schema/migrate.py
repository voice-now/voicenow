"""Legacy agent-shape migration and the tenant's published flow lookup.

Part of :mod:`src.flow.schema`; see its package docstring.
"""
from __future__ import annotations

from typing import Any

from .catalog import DEFAULT_RULES, FLOW_VERSION, TEMPLATES
from .normalize import build_flow, normalize_flow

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
