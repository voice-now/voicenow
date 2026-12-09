#!/usr/bin/env python3
"""Flow-schema fixture for slice 5c: every flow definition the module can build.

Run on two trees and compare byte for byte::

    python scripts/slice5c_flow_schema_fixture.py artifacts/slice5c_flow_base.json
    python scripts/slice5c_flow_schema_fixture.py artifacts/slice5c_flow_after.json
    cmp artifacts/slice5c_flow_base.json artifacts/slice5c_flow_after.json

The same file can be pointed at another checkout with ``SLICE5C_ROOT``::

    SLICE5C_ROOT=/path/to/base PYTHONPATH=/path/to/base \
        python /path/to/worktree/scripts/slice5c_flow_schema_fixture.py \
        artifacts/slice5c_flow_base.json

Covered, all pure and offline:

* the shared constants and both schema documents (``FLOW_SCHEMA``,
  ``AUTOMATION_SCHEMA``, the whole ``CATALOG``);
* ``build_flow`` for every agent template x every catalog vertical, plus
  ``template_libs``/``template_automations`` and every need-library entry;
* normalisation (fields, needs, rules, whole documents) and ``coerce_flow``
  errors for valid and invalid raw documents;
* the validator's error strings for invalid flow and automation documents;
* legacy migration for every legacy template and intent combination,
  ``flow_from_tenant`` for stored and legacy tenants, ``legacy_unmapped`` and
  ``default_flow_for_vertical``.

Every value (ids, steps, transitions, required fields, error text) is compared;
a renamed ID or a changed default shows up as a diff.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("SLICE5C_ROOT") or Path(__file__).resolve().parent.parent).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def _dump(value):
    """Stable JSON text: sorted keys, tuples as lists."""
    return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str))


def _outcome(func, *args, **kwargs):
    """Call ``func`` and turn an exception into a stable description."""
    try:
        return {"ok": True, "value": _dump(func(*args, **kwargs))}
    except Exception as exc:  # noqa: BLE001 - the fixture records, never hides
        return {"ok": False, "error": type(exc).__name__, "message": str(exc)}


def _raw_documents() -> list:
    """Raw documents used for normalisation, coercion and validation."""
    return [
        None,
        {},
        {"version": 1, "template": "blank", "needs": [], "rules": {}},
        {
            "version": 1,
            "template": "receptionist",
            "needs": [
                {
                    "id": "n_1",
                    "lib": "reservasi",
                    "on": True,
                    "name": "Reservasi meja",
                    "when": ["reservasi", " "],
                    "sample": "mau reservasi",
                    "fields": [
                        {"key": "nama", "label": "Nama", "type": "text", "req": True,
                         "ask": "Siapa namanya?", "unit": "orang", "sample": "Budi", "max": "4"},
                        {"key": "tanggal", "label": "Tanggal", "type": "date", "req": True},
                        {"key": "catatan", "label": "Catatan", "type": "bogus", "req": False,
                         "options": ["a", " ", "b"], "max": "bukan-angka"},
                    ],
                    "action": "capture",
                    "link": "https://contoh.id",
                },
                {
                    "id": "n_2", "lib": "keluhan", "on": "yes", "name": "Keluhan",
                    "when": "bukan-list", "fields": "bukan-list", "action": "handoff",
                    "link": "", "automation": "tpl-1",
                },
                "bukan-objek",
            ],
            "rules": {"afterHours": "info", "silence": 0, "spam": False, "faq": True, "unsure": "reask"},
            "closing": "  Terima kasih  ",
            "legacy_nr16": True,
        },
        {
            "template": "salah",
            "needs": [
                {"id": "dup", "action": "bogus", "fields": [{"key": "x"}, {"key": "x"}]},
                {"id": "dup", "action": "capture"},
                {"fields": [{"type": "bogus"}]},
                {"fields": ["bukan-objek"]},
            ],
            "rules": {"afterHours": "nol", "unsure": "mungkin"},
        },
        {"template": "restaurant", "needs": "bukan-list", "rules": "bukan-objek"},
        {"template": "support", "needs": [{"fields": [{"type": "number"}]}]},
    ]


def _invalid_flows() -> list:
    return [
        None,
        {},
        [],
        "bukan-dokumen",
        {"version": "satu", "template": "blank", "needs": [], "rules": {}},
        {"version": 1, "template": "salah", "needs": [], "rules": {}},
        {"version": 1, "template": "blank", "needs": {}},
        {"version": 1, "template": "blank", "needs": [], "rules": [], "extra": True},
        {"version": 1, "template": "blank", "needs": [{"id": "", "lib": "", "on": True,
                                                      "name": "", "when": [], "fields": [],
                                                      "action": "salah", "link": "", "automation": ""}],
         "rules": {"afterHours": "capture", "silence": True, "spam": True, "faq": True,
                   "unsure": "escalate"}},
        {"version": 1, "template": "blank",
         "needs": [{"id": "n_1", "lib": "", "on": True, "name": "",
                    "when": [], "fields": [{"key": "nama", "label": "N", "type": "bogus",
                                            "req": True, "ask": ""}],
                    "action": "capture", "link": "", "automation": ""}],
         "rules": {"afterHours": "capture", "silence": True, "spam": True, "faq": True,
                   "unsure": "escalate"}},
    ]


def _legacy_cases() -> list:
    cases = []
    for template in ("restoran", "villa", "klinik", "retail", "kustom", "receptionist", "salah", ""):
        for intents in (
            None,
            {},
            {"reservation": False},
            {"escalation": False},
            {"faq": False},
            {"reservation": False, "escalation": False, "faq": False},
        ):
            cases.append(
                {
                    "agent_config": {
                        "rules": {"after_hours": "info_only", "unsure": "reask",
                                  "collect": {"name": False, "pax": False}},
                    },
                    "workflow_config": {
                        "template": template,
                        "intents": intents,
                        "fallback": "offer_staff",
                        "closing": "Sampai jumpa",
                        "auto_routing": True,
                        "timeout_seconds": 20,
                    },
                    "vertical": "" if template == "villa" else "restaurant",
                }
            )
    cases.extend(
        [
            {"agent_config": None, "workflow_config": None, "vertical": ""},
            {"agent_config": {"rules": {"collect": "immediate"}},
             "workflow_config": {"template": "restoran", "fallback": "retry"}, "vertical": ""},
            {"agent_config": {"rules": {"collect": {"name": True, "pax": True}}},
             "workflow_config": {"template": "klinik", "intents": {"reservation": False},
                                 "closing": "  "}, "vertical": "clinic"},
            {"agent_config": {"rules": "bukan-objek"},
             "workflow_config": {"intents": "bukan-objek", "fallback": "unknown"}, "vertical": ""},
        ]
    )
    return cases


def collect() -> dict:
    from src.flow import schema as s

    verticals = [v["id"] for v in s.CATALOG["verticals"]]
    templates = list(s.TEMPLATES)
    raw_docs = _raw_documents()

    flows = []
    for template in templates:
        for vertical in verticals:
            flows.append(
                {
                    "template": template,
                    "vertical": vertical,
                    "libs": s.template_libs(template, vertical),
                    "automations": s.template_automations(template, vertical),
                    "flow": s.build_flow(template, vertical),
                    "valid": s.validate_flow(s.build_flow(template, vertical)),
                }
            )

    link_map = {"tpl-a": "row-a", "tpl-b": "row-b"}
    linked = []
    for template in templates:
        flow = s.build_flow(template, "restaurant")
        linked.append(
            {
                "template": template,
                "linked": s.link_automations(flow, link_map),
                "linked_empty": s.link_automations(flow, {}),
            }
        )

    legacy = []
    for case in _legacy_cases():
        agent = case["agent_config"]
        workflow = case["workflow_config"]
        legacy.append(
            {
                "case": case,
                "migrate": _outcome(s.migrate_legacy, agent, workflow, vertical=case["vertical"]),
                "unmapped": _outcome(s.legacy_unmapped, agent, workflow),
                "from_tenant": _outcome(s.flow_from_tenant, agent, workflow,
                                        vertical=case["vertical"]),
            }
        )

    stored = {
        "flow": {
            "template": "receptionist",
            "needs": [{"lib": "hubungi", "name": "Minta dihubungi", "when": ["hubungi"],
                       "fields": [], "action": "handoff"}],
            "rules": {"unsure": "reask"},
        }
    }
    tenant_cases = [
        {"agent_config": stored, "workflow_config": None, "vertical": "clinic"},
        {"agent_config": {"flow": {"needs": None}}, "workflow_config": {"template": "villa"},
         "vertical": ""},
        {"agent_config": {"flow": "bukan-objek"}, "workflow_config": None, "vertical": ""},
    ]

    return {
        "constants": {
            "FLOW_VERSION": s.FLOW_VERSION,
            "DEFAULT_RULES": _dump(s.DEFAULT_RULES),
            "LOCKED_RULES": _dump(s.LOCKED_RULES),
            "FIELD_TYPES": _dump(s.FIELD_TYPES),
            "ACTIONS": _dump(s.ACTIONS),
            "TEMPLATES": _dump(s.TEMPLATES),
            "TRIGGER_TYPES": _dump(s.TRIGGER_TYPES),
            "STEP_TYPES": _dump(s.STEP_TYPES),
            "CATALOG": _dump(s.CATALOG),
            "FLOW_SCHEMA": _dump(s.FLOW_SCHEMA),
            "AUTOMATION_SCHEMA": _dump(s.AUTOMATION_SCHEMA),
            "_INTENT_RESERVATION_LIBS": _dump(s._INTENT_RESERVATION_LIBS),
            "_LEGACY_TEMPLATE": _dump(s._LEGACY_TEMPLATE),
            "LEGACY_UNMAPPED": _dump(s.LEGACY_UNMAPPED),
        },
        "need_library": [
            {"lib": lib, "need": _outcome(s.need_from_library, lib, index)}
            for index, lib in enumerate(s.CATALOG["needLibrary"])
        ],
        "need_library_unknown": _outcome(s.need_from_library, "tidak-ada"),
        "flows": flows,
        "linked": linked,
        "raw_documents": [
            {"raw": session,
             "normalized": s.normalize_flow(session),
             "coerced": _outcome(s.coerce_flow, session),
             "invalid": _dump(s.validate_flow(session))}
            for session in raw_docs
        ],
        "normalize_pieces": [
            {"rules": raw, "normalized": s.normalize_rules(raw)}
            for raw in (None, {}, {"afterHours": "info"}, {"afterHours": "nol"},
                        {"silence": 0, "spam": False, "faq": True, "unsure": "reask"},
                        {"unsure": "mungkin"}, "bukan-objek")
        ],
        "validate": {
            "flows": [{"doc": doc, "errors": _dump(s.validate_flow(doc))}
                      for doc in _invalid_flows()],
            "automations": [
                {"doc": doc, "errors": _dump(s.validate_automation(doc))}
                for doc in (
                    None,
                    {},
                    [],
                    {"name": "x", "trigger": "salah", "steps": []},
                    {"name": "x", "trigger": "ticket.created", "steps": [
                        {"id": "s1", "type": "salah"}]},
                )
            ],
        },
        "templates": [
            {"template": template,
             "entry": s.template_entry(template),
             "libs": {vertical: s.template_libs(template, vertical) for vertical in verticals},
             "automations": {vertical: s.template_automations(template, vertical)
                             for vertical in verticals}}
            for template in templates
        ],
        "automation_libs": [
            {"lib": lib, "automation": s.automation_lib(lib)}
            for lib in list(s.CATALOG["needLibrary"]) + ["tidak-ada", ""]
        ],
        "legacy": legacy,
        "flow_from_tenant": [
            {"case": case, "result": _outcome(s.flow_from_tenant, case["agent_config"],
                                              case["workflow_config"],
                                              vertical=case["vertical"])}
            for case in tenant_cases
        ],
        "defaults": [
            {"vertical": vertical, "flow": s.default_flow_for_vertical(vertical)}
            for vertical in [""] + verticals
        ],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(__file__).name} <output.json>", file=sys.stderr)
        return 2
    payload = collect()
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    Path(argv[1]).write_text(text + "\n", encoding="utf-8")
    print(f"wrote {argv[1]} ({len(text)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
