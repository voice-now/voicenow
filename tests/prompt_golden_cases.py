"""Case matrix for the prompt-layer golden-output test.

Every public builder in ``src/prompts`` (system-prompt composers, section
helpers, flow/workflow renderers, knowledge renderers) is exercised across both
locales, several tenant configurations and both prompt modes. The rendered text
is reduced to a sha256 so the fixture stays small; a hash mismatch means at
least one byte of rendered prompt changed.

Time is frozen (see :func:`frozen_clock`) so ``WAKTU``/``TANGGAL``/greeting
output is deterministic. Environment variables that change rendering are pinned
per case; an unset variable is represented by ``None``.

This module is imported by ``tests/test_prompt_golden.py`` and by
``scripts/regen_prompt_golden.py``; it must not depend on pytest.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_KB = REPO_ROOT / "data" / "knowledge.example.yaml"

FROZEN_TIME = (2026, 3, 4, 9, 30)  # Wednesday, 09:30 Asia/Makassar
AGENT_TZ = "Asia/Makassar"


# --------------------------------------------------------------------------- #
# Deterministic clock: patch the stdlib ``datetime`` class that every prompt
# renderer imports lazily inside its function body.
# --------------------------------------------------------------------------- #


def _make_frozen_datetime():
    class FrozenDateTime(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            base = cls(*FROZEN_TIME)
            return base.replace(tzinfo=tz) if tz is not None else base

        @classmethod
        def utcnow(cls):
            return cls(*FROZEN_TIME)

    return FrozenDateTime


@contextlib.contextmanager
def frozen_clock():
    """Freeze ``datetime.datetime.now`` for the duration of the block."""
    saved = _dt.datetime
    _dt.datetime = _make_frozen_datetime()
    try:
        yield
    finally:
        _dt.datetime = saved


# --------------------------------------------------------------------------- #
# Environment / renderer toggles
# --------------------------------------------------------------------------- #

BASELINE_ENV: dict[str, str | None] = {
    "DEMO_KNOWLEDGE_PATH": str(EXAMPLE_KB),
    "AGENT_TZ": AGENT_TZ,
    "OMNI_AGENT_NAME": None,
    "TENANT_VERTICAL": None,
    "CAPTURE_FOLLOWUP": None,
    "NFX_NOW_ISO": None,
    "TTFA_DISABLE_MARKUP": None,
}


@contextlib.contextmanager
def env_scope(overrides: dict[str, str | None]):
    saved = {k: os.environ.get(k) for k in set(BASELINE_ENV) | set(overrides)}
    try:
        merged = {**BASELINE_ENV, **overrides}
        for key, value in merged.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


@contextlib.contextmanager
def markup_scope(enabled: bool | None):
    """Force ``tts_markup_allowed`` when a case needs the markup branch.

    Production returns False; the ``True`` cases keep the markup rule text
    pinned so a future toggle cannot silently drift.
    """
    if enabled is None:
        yield
        return
    from src.prompts import tts as tts_mod

    saved = tts_mod.tts_markup_allowed
    tts_mod.tts_markup_allowed = lambda: enabled
    try:
        yield
    finally:
        tts_mod.tts_markup_allowed = saved


@dataclass(frozen=True)
class Case:
    """One rendered output: identifier, env, markup toggle, thunk."""

    case_id: str
    fn: object
    env: dict[str, str | None] = field(default_factory=dict)
    markup: bool | None = None


def _result(fn) -> str:
    try:
        return fn()
    except Exception as exc:  # a raised error is part of the pinned behaviour
        return f"RAISED {type(exc).__name__}: {exc}"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Shared inputs
# --------------------------------------------------------------------------- #


class _Hour:
    """Minimal clock object for ``time_salutation`` (takes ``.hour`` only)."""

    def __init__(self, hour: int):
        self.hour = hour


_TENANT_MINIMAL: dict = {}

_TENANT_OLD = {
    "agent_name": "Rina",
    "address": "Jl. Sunset No. 8, Seminyak",
    "personality": "ramah",
    "kb_basic": {"business_hours": "09.00-21.00", "services": "Villa & spa"},
}

_TENANT_FULL = {
    "agent_name": "Sari",
    "address": "Jl. Danau Tamblingan 21",
    "personality": "antusias",
    "greeting": "Halo, Warung Sari.",
    "persona": "Ramah dan sabar. Panggil saya {agent_name}.",
    "description": "Warung makan keluarga sejak 1998.",
    "kb_basic": {
        "business_hours": "Senin-Minggu 10.00-22.00, Selasa tutup",
        "services": "Makan malam, acara privat",
    },
    "exemplars": {
        "id": "Caller: Halo\n[tool: create_ticket(kebutuhan=\"meja\")]",
        "en": "Caller: Hello\n[tool: create_ticket(kebutuhan=\"table\")]",
        "fr": "ignored",
    },
    "rules": {
        "collect": {"name": True, "phone": True, "pax": True},
        "unsure": "escalate",
        "human_request": "transfer",
        "after_hours": "answer_note",
    },
    "workflow_config": {
        "intents": {"faq": False, "reservation": False},
        "fallback": "offer_staff",
        "closing": "Terima kasih sudah menelepon.",
    },
}

_TENANT_KNOWLEDGE_HEAVY = {
    "agent_name": "Dewi",
    "address": "",
    "personality": "formal",
    "address_register": "bapak_ibu",
    "description": "Klinik keluarga dengan layanan umum dan gigi.",
    "kb_basic": {
        "business_hours": "Senin-Sabtu 08.00-20.00",
        "services": "Pemeriksaan umum, gigi, vaksinasi",
    },
    "rules": {
        "collect": {"name": True, "phone": True, "pax": False},
        "unsure": "reask",
        "human_request": "callback",
        "after_hours": "info_only",
    },
}

_CLOSED_HOURS_CFG = {
    "agent_name": "Rina",
    "kb_basic": {"business_hours": "09.00-17.00"},
    "rules": {"after_hours": "answer_note"},
}

_FLOW = None


def _flow_config():
    global _FLOW
    if _FLOW is None:
        from src.flow.schema import build_flow

        _FLOW = build_flow("receptionist", "restaurant")
    # Hand out a deep copy so a renderer can never mutate the shared fixture.
    import copy

    return copy.deepcopy(_FLOW)


# --------------------------------------------------------------------------- #
# Template/section builders
# --------------------------------------------------------------------------- #


def _template_cases() -> list[Case]:
    from src.prompts import templates as T

    cases: list[Case] = []

    def add(case_id, fn, env=None, markup=None):
        cases.append(Case(case_id, fn, env or {}, markup))

    # ---- locale plumbing --------------------------------------------------
    for loc in ("en", "id", "fr", None):
        add(f"template.persona_template[{loc}]", lambda loc=loc: T.persona_template(loc))
        add(f"template.persona_template_pos[{loc}]",
            lambda loc=loc: T.persona_template(loc).format(
                agent_name="Rina", business_name="Villa Demo", location="Bali"))
        add(f"template.strip_location[{loc}]",
            lambda loc=loc: T.strip_location_clause(T.persona_template(loc), loc))
        add(f"template.staff_persona_s2s[{loc}]", lambda loc=loc: T.staff_persona_s2s(loc))
        add(f"template.staff_persona_s2s_pos[{loc}]",
            lambda loc=loc: T.staff_persona_s2s(loc).format(
                agent_name="Rizky", business_name="Villa Demo", location="Bali"))
        add(f"template.markup_rules[{loc}]", lambda loc=loc: T.markup_rules(loc))
        add(f"template.contoh_dialog[{loc}]", lambda loc=loc: T.contoh_dialog(loc))
        add(f"template.contoh_dialog_s2s[{loc}]", lambda loc=loc: T.contoh_dialog_s2s(loc))
        add(f"template.angka_rules[{loc}]", lambda loc=loc: T.angka_rules(loc))
        add(f"template.angka_rules_s2s[{loc}]", lambda loc=loc: T.angka_rules_s2s(loc))
        add(f"template.aturan_tool_s2s[{loc}]", lambda loc=loc: T.aturan_tool_s2s(loc))
        add(f"template.bahasa_rules[legacy,{loc}]", lambda loc=loc: T.bahasa_rules(locale=loc))
        add(f"template.bahasa_rules[s2s,{loc}]",
            lambda loc=loc: T.bahasa_rules(mode="s2s", locale=loc))

    # ---- persona tone blocks ---------------------------------------------
    for tone in T.PERSONALITY_BLOCKS:
        for register in T.ADDRESS_REGISTERS:
            for loc in ("en", "id"):
                add(f"template.personality[{tone},{register},{loc}]",
                    lambda tone=tone, register=register, loc=loc:
                    T.personality_block(tone, register, locale=loc))

    # ---- address register tables -----------------------------------------
    for register in T.ADDRESS_REGISTERS:
        for loc in ("en", "id"):
            add(f"template.address_block[{register},{loc}]",
                lambda register=register, loc=loc: repr(T.address_block(register, loc)))
        add(f"template.address_en[{register}]",
            lambda register=register: repr(T.address_en(register)))
    add("template.address_block[unknown,en]",
        lambda: repr(T.address_block("bogus", "en")))
    add("template.address_en[unknown]", lambda: repr(T.address_en("bogus")))

    # ---- speech / situations / capture -----------------------------------
    for register in T.ADDRESS_REGISTERS:
        for loc in ("en", "id"):
            for markup in (False, True):
                add(f"template.bicara[{register},{loc},markup={markup}]",
                    lambda register=register, loc=loc, markup=markup:
                    T.bicara_rules(register, markup=markup, locale=loc))
            add(f"template.bicara_s2s[{register},{loc}]",
                lambda register=register, loc=loc:
                T.bicara_rules(register, markup=True, mode="s2s", locale=loc))
            add(f"template.situasi[{register},{loc}]",
                lambda register=register, loc=loc: T.situasi_rules(register, locale=loc))
            add(f"template.situasi_mini[{register},{loc}]",
                lambda register=register, loc=loc: T.situasi_mini_s2s(register, locale=loc))
            add(f"template.panduan_suara[{register},{loc}]",
                lambda register=register, loc=loc: T.panduan_suara_s2s(register, locale=loc))
            for followup in (None, True, False):
                for mode in ("legacy", "s2s"):
                    add(f"template.konfirmasi[{register},{loc},{mode},followup={followup}]",
                        lambda register=register, loc=loc, mode=mode, followup=followup:
                        T.konfirmasi_rules(register, followup=followup, mode=mode, locale=loc))
            add(f"template.konfirmasi_callid[{register},{loc}]",
                lambda register=register, loc=loc:
                T.konfirmasi_rules(register, call_id="call-42", locale=loc))

    for verbosity in (None, "ringkas", "seimbang", "hangat", "bogus"):
        for loc in ("en", "id"):
            add(f"template.panduan_suara_verbosity[{verbosity},{loc}]",
                lambda verbosity=verbosity, loc=loc:
                T.panduan_suara_s2s("profesional", verbosity=verbosity, locale=loc))

    # ---- variants ---------------------------------------------------------
    for register in T.ADDRESS_REGISTERS:
        for kind in ("unknown", "staf", "catat", "bogus"):
            for loc in ("en", "id"):
                add(f"template.closing[{register}.{kind},{loc}]",
                    lambda register=register, kind=kind, loc=loc:
                    T.closing_variant(kind, register, locale=loc))
                add(f"template.closing_callid[{register}.{kind},{loc}]",
                    lambda register=register, kind=kind, loc=loc:
                    T.closing_variant(kind, register, call_id="call-7", locale=loc))
        for loc in ("en", "id"):
            add(f"template.pick_variant[{register}.unknown,{loc}]",
                lambda register=register, loc=loc:
                T.pick_variant(f"{register}.unknown", "call-7", locale=loc))

    # ---- s2s tool compaction ---------------------------------------------
    from src.tools import TOOLS_SCHEMA

    add("template.compact_tools[s2s,en]", lambda: repr(T.compact_tools_for_s2s(TOOLS_SCHEMA)))
    add("template.compact_tools[s2s,id]",
        lambda: repr(T.compact_tools_for_s2s(TOOLS_SCHEMA, locale="id")))
    add("template.compact_tools[None]", lambda: repr(T.compact_tools_for_s2s(None)))
    add("template.compact_tools[empty]", lambda: repr(T.compact_tools_for_s2s([])))
    add("template.compact_tools[unknown-tool]", lambda: repr(T.compact_tools_for_s2s(
        [{"type": "function", "function": {"name": "unknown", "description": "keep me",
                                           "parameters": {"type": "object"}}}])))
    for name in ("create_ticket", "escalate", "search_business_info", "unknown"):
        for loc in ("en", "id"):
            add(f"template.tool_desc[{name},{loc}]",
                lambda name=name, loc=loc: repr(T.tool_desc_s2s(name, loc)))
    for case_id, env, fn in (
        ("template.capture_followup[unset]", {}, lambda: repr(T.capture_followup_enabled())),
        ("template.capture_followup[1]", {"CAPTURE_FOLLOWUP": "1"},
         lambda: repr(T.capture_followup_enabled())),
        ("template.capture_followup[0]", {"CAPTURE_FOLLOWUP": "0"},
         lambda: repr(T.capture_followup_enabled())),
    ):
        add(case_id, fn, env)

    return cases


# --------------------------------------------------------------------------- #
# Section helpers + knowledge renderers
# --------------------------------------------------------------------------- #


def _section_cases() -> list[Case]:
    from src.prompts import knowledge, sections

    cases: list[Case] = []

    def add(case_id, fn, env=None):
        cases.append(Case(case_id, fn, env or {}))

    # ---- KB renderers -----------------------------------------------------
    for name in ("offerings", "policies", "faq", "legal", "payment"):
        add(f"knowledge.render_section[{name}]",
            lambda name=name: knowledge.render_section(name))
    add("knowledge.render_info_inti", lambda: knowledge.render_info_inti())
    add("knowledge.identity", lambda: repr(knowledge.identity()))

    # ---- section-level renderers -----------------------------------------
    add("sections.render_objections[full]",
        lambda: sections.render_objections(
            {"objections": [{"q": "Mahal?", "a": "Ada diskon."}, {"q": "", "a": "x"}]}))
    add("sections.render_objections[empty]", lambda: sections.render_objections({}))
    for loc in ("en", "id"):
        add(f"sections.render_objections[{loc}]",
            lambda loc=loc: sections.render_objections(
                {"objections": [{"q": "Kenapa?", "a": "Karena."}]}, loc))

    add("sections.info_inti", lambda: sections._render_info_inti())
    for mode in ("legacy", "s2s"):
        for loc in ("en", "id"):
            add(f"sections.render_angka[{mode},{loc}]",
                lambda mode=mode, loc=loc: sections._render_angka(mode, loc))
            add(f"sections.render_bicara[{mode},{loc}]",
                lambda mode=mode, loc=loc: sections._render_bicara(mode, loc))
            add(f"sections.render_contoh_dialog[{mode},{loc}]",
                lambda mode=mode, loc=loc: repr(sections._render_contoh_dialog(mode, loc)))
            add(f"sections.render_tools[{mode},{loc}]",
                lambda mode=mode, loc=loc: sections._build_tools_section(mode=mode, locale=loc))

    for allowed in (None, [], ["search_business_info"], ["create_ticket", "bogus"]):
        for mode in ("legacy", "s2s"):
            for loc in ("en", "id"):
                add(f"sections.render_tools_allowed[{allowed},{mode},{loc}]",
                    lambda allowed=allowed, mode=mode, loc=loc:
                    sections._build_tools_section(allowed=allowed, mode=mode, locale=loc))

    for name in ("ATURAN_BICARA", "KONFIRMASI", "TOOL", "CONTOH_DIALOG", "UNKNOWN"):
        for loc in ("en", "id"):
            for allowed in (None, [], ["search_business_info"]):
                add(f"sections.demo_sales[{name},{loc},{allowed}]",
                    lambda name=name, loc=loc, allowed=allowed:
                    sections._demo_sales_section(name, loc, allowed))

    # ---- persona / goal ---------------------------------------------------
    for loc in ("en", "id"):
        for mode in ("legacy", "s2s"):
            for agent_name in (None, "", "Sari", "Example Business"):
                add(f"sections.render_persona[{mode},{loc},{agent_name}]",
                    lambda mode=mode, loc=loc, agent_name=agent_name:
                    sections._render_persona(mode=mode, agent_name=agent_name, locale=loc))
        for override in (None, "", "ramah", "bogus"):
            add(f"sections.render_persona_override[{override},{loc}]",
                lambda override=override, loc=loc:
                sections._render_persona(personality_override=override, locale=loc))
    add("sections.render_persona[vertical=restaurant]",
        lambda: sections._render_persona(mode="legacy", locale="en"),
        {"TENANT_VERTICAL": "restaurant"})
    add("sections.render_persona[vertical=unknown]",
        lambda: sections._render_persona(mode="legacy", locale="en"),
        {"TENANT_VERTICAL": "no-such-vertical"})

    for mode in ("legacy", "s2s"):
        add(f"sections.render_goal[none,{mode}]", lambda mode=mode: repr(sections._render_goal(mode)))
        add(f"sections.render_goal[restaurant,{mode}]",
            lambda mode=mode: repr(sections._render_goal(mode)),
            {"TENANT_VERTICAL": "restaurant"})
        add(f"sections.render_goal[villa,{mode}]",
            lambda mode=mode: repr(sections._render_goal(mode)),
            {"TENANT_VERTICAL": "villa"})

    # ---- time -------------------------------------------------------------
    for loc in ("en", "id", "fr"):
        add(f"sections.render_waktu[{loc}]", lambda loc=loc: sections._render_waktu(loc))
        add(f"sections.render_tanggal_s2s[{loc}]",
            lambda loc=loc: sections._render_tanggal_s2s(locale=loc))
        add(f"sections.render_s2s_now_line[{loc}]",
            lambda loc=loc: sections.render_s2s_now_line(loc))
    add("sections.render_waktu[tz=Asia/Jakarta]",
        lambda: sections._render_waktu("en"), {"AGENT_TZ": "Asia/Jakarta"})

    # ---- section selection ------------------------------------------------
    for intent in ("default", "price", "booking", "policy", "support", "legal", "info", "bogus"):
        add(f"sections.selected_section_names[{intent}]",
            lambda intent=intent: repr(sections.selected_section_names(intent)))

    # ---- rendered KB section constants ------------------------------------
    add("sections.SECTIONS_names", lambda: repr([name for name, _ in sections.SECTIONS]))
    add("sections.constants", lambda: repr(
        (sections.DEFAULT_PERSONA, sections.agent_name_s2s("Asisten", "Villa Demo"),
         sections.agent_name_s2s("Sari", "Villa Demo"))))

    return cases


# --------------------------------------------------------------------------- #
# Knowledge-file variants: register, verbosity, exemplars, legal/payment.
# Rendered through ``knowledge.draft_scope`` so the file on disk is untouched.
# --------------------------------------------------------------------------- #

_KB_VARIANTS = {
    "kak": {
        "identity": {
            "name": "Warung Sari",
            "agent_name": "Sari",
            "address_register": "kak",
            "verbosity": "ringkas",
            "address": "Jl. Danau Tamblingan 21",
            "description": "Warung keluarga.",
        },
        "offerings": [{"id": "nasi", "name": "Nasi Campur", "price": 45000}],
        "policies": {
            "business_hours": "10.00-22.00",
            "checkin": "14.00",
            "checkout": "12.00",
            "cancellation_days": 2,
            "breakfast_included": True,
        },
        "faq": [{"q": "Buka jam berapa?", "a": "Pukul 10.00."}],
        "legal": {"terms": ["Syarat layanan."], "privacy": ["Data dipakai untuk booking."]},
        "payment": {"methods": "Tunai, QRIS", "billing_cycle": "Saat konfirmasi"},
        "exemplars": {
            "id": 'Caller: Halo\nAgent: "Halo."\n[tool: create_ticket(kebutuhan="meja")]',
            "en": 'Caller: Hello\nAgent: "Hello."',
        },
    },
    "netral": {
        "identity": {
            "name": "Klinik Sehat",
            "agent_name": "Dewi",
            "address_register": "netral",
            "verbosity": "seimbang",
            "address": "Jl. Melati 5",
            "services": "Pemeriksaan umum",
        },
        "offerings": [],
        "policies": {},
        "faq": [],
        "legal": {},
        "payment": {},
    },
    "bapak": {
        "identity": {
            "name": "PT Villa Demo, S.Pd.",
            "agent_name": "Villa Demo",
            "address_register": "bapak_ibu",
            "verbosity": "hangat",
            "location": "Seminyak",
            "parking": "Gratis",
        },
        "offerings": [{"id": "std", "name": "Standard", "pax": 2, "price": 750000, "pool": "private"}],
        "policies": {"business_hours": "09.00-21.00"},
        "faq": [],
    },
    "empty": {
        "identity": {},
        "offerings": [],
        "policies": {},
        "faq": [],
    },
}


def _draft_cases() -> list[Case]:
    from src.prompts import knowledge, sections
    from src.prompts.tenant_prompt import build_tenant_system_prompt

    def in_draft(fn, data):
        def render():
            from src.prompts import knowledge as kb

            with kb.draft_scope(data):
                return fn()

        return render

    cases: list[Case] = []
    for variant, data in _KB_VARIANTS.items():
        for section in ("offerings", "policies", "faq", "legal", "payment"):
            cases.append(Case(
                f"draft.{variant}.render_section[{section}]",
                in_draft(lambda section=section: knowledge.render_section(section), data),
            ))
        cases.append(Case(f"draft.{variant}.info_inti",
                          in_draft(knowledge.render_info_inti, data)))
        for loc in ("en", "id"):
            for mode in ("legacy", "s2s"):
                cases.append(Case(
                    f"draft.{variant}.persona[{mode},{loc}]",
                    in_draft(lambda mode=mode, loc=loc: sections._render_persona(
                        mode=mode, locale=loc), data),
                ))
                cases.append(Case(
                    f"draft.{variant}.bicara[{mode},{loc}]",
                    in_draft(lambda mode=mode, loc=loc: sections._render_bicara(mode, loc), data),
                ))
                cases.append(Case(
                    f"draft.{variant}.contoh[{mode},{loc}]",
                    in_draft(lambda mode=mode, loc=loc:
                             sections._render_contoh_dialog(mode, loc), data),
                ))
                cases.append(Case(
                    f"draft.{variant}.system[{mode},{loc}]",
                    in_draft(lambda mode=mode, loc=loc: sections.build_system_prompt(
                        mode=mode, locale=loc), data),
                ))
                cases.append(Case(
                    f"draft.{variant}.tenant[{mode},{loc}]",
                    in_draft(lambda mode=mode, loc=loc: build_tenant_system_prompt(
                        dict(_TENANT_OLD), "Villa Demo", mode=mode, locale=loc), data),
                ))
    return cases


# --------------------------------------------------------------------------- #
# System prompt matrix
# --------------------------------------------------------------------------- #

_SYSTEM_PROMPT_CASES = (
    ("default", {}, {}),
    ("en.default", {"locale": "en"}, {}),
    ("id.default", {"locale": "id"}, {}),
    ("en.s2s", {"mode": "s2s"}, {}),
    ("id.s2s", {"mode": "s2s", "locale": "id"}, {}),
    ("en.price", {"intent": "price"}, {}),
    ("id.price", {"intent": "price", "locale": "id"}, {}),
    ("en.booking", {"intent": "booking"}, {}),
    ("en.policy", {"intent": "policy"}, {}),
    ("en.support", {"intent": "support"}, {}),
    ("en.legal", {"intent": "legal"}, {}),
    ("en.info", {"intent": "info"}, {}),
    ("en.demo", {"demo": True}, {}),
    ("id.demo", {"demo": True, "locale": "id"}, {}),
    ("en.demo_s2s", {"demo": True, "mode": "s2s"}, {}),
    ("id.demo_s2s", {"demo": True, "mode": "s2s", "locale": "id"}, {}),
    ("en.demo_hero", {"demo": True, "demo_context": "hero"}, {}),
    ("en.demo_pricing", {"demo_context": "pricing"}, {}),
    ("id.demo_pricing_idlocale", {"demo_context": "pricing", "locale": "id"}, {}),
    ("en.demo_pricing_demolocale", {"demo_context": "pricing", "demo_locale": "en"}, {}),
    ("en.demo_language", {"demo_context": "language"}, {}),
    ("en.demo_usecase", {"demo_context": "use-case"}, {}),
    ("en.persona_override", {"persona_override": "Kamu adalah Sari dari Warung Sari."}, {}),
    ("en.persona_override_token",
     {"persona_override": "Kamu adalah {agent_name}, resepsionis."}, {}),
    ("en.persona_override_blank", {"persona_override": "   "}, {}),
    ("en.persona_override_demo_ceiling",
     {"persona_override": "Halo. Hard limit: two sentences and one question per turn; "
                          "prioritize the core answer without extra claims. Selesai.",
      "demo": True}, {}),
    ("en.tone_antusias", {"tone": "antusias"}, {}),
    ("id.tone_formal", {"tone": "formal", "locale": "id"}, {}),
    ("en.tone_invalid", {"tone": "bogus"}, {}),
    ("en.tools_none", {"allowed_tools": None}, {}),
    ("en.tools_empty", {"allowed_tools": []}, {}),
    ("en.tools_subset", {"allowed_tools": ["search_business_info"]}, {}),
    ("en.tools_unknown", {"allowed_tools": ["nope"]}, {}),
    ("en.agent_name", {"agent_name": "Sari"}, {}),
    ("en.agent_name_blank", {"agent_name": "  "}, {}),
    ("en.call_id", {"call_id": "call-42"}, {}),
    ("id.call_id", {"call_id": "call-42", "locale": "id"}, {}),
    ("en.all_options", {"persona_override": "Kamu adalah {agent_name}.", "tone": "ramah",
                        "allowed_tools": ["search_business_info"], "demo_context": "hero",
                        "agent_name": "Sari", "call_id": "call-42"}, {}),
    ("en.vertical_restaurant", {}, {"TENANT_VERTICAL": "restaurant"}),
    ("id.vertical_restaurant", {"locale": "id"}, {"TENANT_VERTICAL": "restaurant"}),
    ("en.s2s_vertical_villa", {"mode": "s2s"}, {"TENANT_VERTICAL": "villa"}),
)

# (case id, kwargs, env, markup) — the markup branch is production-off today.
_SYSTEM_PROMPT_MARKUP_CASES = (
    ("en.markup", {}, {}, True),
    ("id.markup", {"locale": "id"}, {}, True),
    ("en.markup_s2s", {"mode": "s2s"}, {}, True),
)


def _system_prompt_cases() -> list[Case]:
    from src.prompts.sections import build_system_prompt

    cases = []
    for case_id, kwargs, env in _SYSTEM_PROMPT_CASES:
        cases.append(Case(
            f"system.{case_id}",
            lambda kwargs=kwargs: build_system_prompt(**kwargs),
            env,
        ))
    for case_id, kwargs, env, markup in _SYSTEM_PROMPT_MARKUP_CASES:
        cases.append(Case(
            f"system.{case_id}",
            lambda kwargs=kwargs: build_system_prompt(**kwargs),
            env,
            markup,
        ))
    return cases


# --------------------------------------------------------------------------- #
# Tenant prompt matrix
# --------------------------------------------------------------------------- #

_TENANT_CASES = (
    ("en.minimal", {}, "", {}, None, None),
    ("id.minimal", {}, "", {}, None, None),
    ("en.minimal_s2s", {"mode": "s2s"}, "", {}, None, None),
    ("en.old", {}, "Villa Demo", {}, None, None),
    ("id.old", {"locale": "id"}, "Villa Demo", {}, None, None),
    ("en.old_s2s", {"mode": "s2s"}, "Villa Demo", {}, None, None),
    ("id.old_s2s", {"mode": "s2s", "locale": "id"}, "Villa Demo", {}, None, None),
    ("en.full", {}, "Warung Sari", {}, None, None),
    ("id.full", {"locale": "id"}, "Warung Sari", {}, None, None),
    ("en.full_s2s", {"mode": "s2s"}, "Warung Sari", {}, None, None),
    ("id.full_s2s", {"mode": "s2s", "locale": "id"}, "Warung Sari", {}, None, None),
    ("en.full_persona", {"persona_name": "Sari"}, "Warung Sari", {}, None, None),
    ("en.full_callid", {"call_id": "call-42"}, "Warung Sari", {}, None, None),
    ("en.knowledge", {}, "Klinik Sehat", {"cfg": "knowledge"}, None, None),
    ("id.knowledge", {"locale": "id"}, "Klinik Sehat", {"cfg": "knowledge"}, None, None),
    ("en.booking_vertical", {"vertical": "restaurant", "persona_name": "Sari"},
     "Warung Sari", {"cfg": "old"}, None, "restaurant"),
    ("en.booking_vertical_s2s", {"vertical": "restaurant", "mode": "s2s"},
     "Warung Sari", {"cfg": "old"}, None, "restaurant"),
    ("en.unknown_vertical", {"vertical": "no-such"}, "Acme", {"cfg": "old"}, None, None),
    ("en.workflow", {}, "Warung Sari", {"cfg": "full"}, None, None),
    ("id.workflow", {"locale": "id"}, "Warung Sari", {"cfg": "full"}, None, None),
    ("en.workflow_explicit", {}, "Warung Sari", {"cfg": "old", "workflow": True}, None, None),
    ("en.flow", {"vertical": "restaurant", "persona_name": "Sari"},
     "Warung Sari", {"cfg": "flow"}, None, None),
    ("id.flow", {"vertical": "restaurant", "persona_name": "Sari", "locale": "id"},
     "Warung Sari", {"cfg": "flow"}, None, None),
    ("en.flow_s2s", {"vertical": "restaurant", "mode": "s2s"},
     "Warung Sari", {"cfg": "flow"}, None, None),
    ("en.flow_plus_workflow", {}, "Warung Sari", {"cfg": "flow_workflow"}, None, None),
    ("en.after_hours_closed", {}, "Villa Demo", {"cfg": "closed"}, "2026-03-04T22:00:00+08:00", None),
    ("en.after_hours_open", {}, "Villa Demo", {"cfg": "closed"}, "2026-03-04T12:00:00+08:00", None),
    ("en.non_dict_config", {}, "Acme", {"cfg": "none"}, None, None),
    ("en.list_config", {}, "Acme", {"cfg": "list"}, None, None),
    ("en.fallback_exemplars", {}, "Acme", {"cfg": "exemplars"}, None, None),
    ("en.flow_fallback", {"vertical": "no-such"}, "Acme", {"cfg": "flow"}, None, None),
    ("en.empty_kb", {}, "Acme", {"cfg": "old", "empty_kb": True}, None, None),
)


def _tenant_prompt_cases() -> list[Case]:
    from src.prompts import tenant_prompt as TP

    cases = []
    for case_id, kwargs, tenant, spec, now_iso, vertical in _TENANT_CASES:
        env: dict[str, str | None] = {}
        if vertical:
            env["TENANT_VERTICAL"] = vertical
        if now_iso:
            env["NFX_NOW_ISO"] = now_iso
        cfg_name = spec.get("cfg", "old")
        if cfg_name == "old":
            agent_config = dict(_TENANT_OLD)
        elif cfg_name == "full":
            agent_config = dict(_TENANT_FULL)
        elif cfg_name == "knowledge":
            agent_config = dict(_TENANT_KNOWLEDGE_HEAVY)
        elif cfg_name == "closed":
            agent_config = dict(_CLOSED_HOURS_CFG)
        elif cfg_name == "flow":
            agent_config = {"flow": _flow_config(), "greeting": "Halo, Warung Sari."}
        elif cfg_name == "flow_workflow":
            agent_config = {"flow": _flow_config(),
                            "workflow_config": {"closing": "Sampai jumpa."}}
        elif cfg_name == "exemplars":
            agent_config = {"exemplars": {"id": "Caller: Hai", "en": "Caller: Hi"}}
        elif cfg_name == "list":
            agent_config = []
        else:
            agent_config = None
        if spec.get("workflow"):
            agent_config = dict(agent_config or {})
            agent_config["workflow_config"] = {
                "intents": {"faq": False, "reservation": False, "escalation": False},
                "fallback": "offer_staff",
                "closing": "Terima kasih.",
            }
        def render(agent_config=agent_config, tenant=tenant, kwargs=kwargs,
                   empty_kb=spec.get("empty_kb", False)):
            if not empty_kb:
                return TP.build_tenant_system_prompt(agent_config, tenant, **kwargs)
            from src.prompts import knowledge

            with knowledge.draft_scope(knowledge.empty_kb()):
                return TP.build_tenant_system_prompt(agent_config, tenant, **kwargs)

        cases.append(Case(f"tenant.{case_id}", render, env))
    return cases


# --------------------------------------------------------------------------- #
# Greeting + workflow + flow helpers
# --------------------------------------------------------------------------- #


def _greeting_cases() -> list[Case]:
    from src.prompts import tenant_prompt as TP

    cases: list[Case] = []

    for hour in (0, 3, 4, 10, 11, 14, 15, 17, 18, 23):
        for loc in ("en", "id", "fr"):
            cases.append(Case(
                f"greeting.time_salutation[{hour},{loc}]",
                lambda hour=hour, loc=loc: TP.time_salutation(_Hour(hour), loc),
            ))

    for loc in ("en", "id"):
        for register in ("kak", "bapak_ibu", "profesional", "netral", "bogus"):
            for business, name in (
                ("Villa Demo", "Rina"),
                ("PT Villa Demo Seminyak, S.Pd.", "Asisten"),
                ("villa-bali.co.id", "Villa Bali"),
                ("", ""),
            ):
                cases.append(Case(
                    f"greeting.default[{loc},{register},{business!r},{name!r}]",
                    lambda loc=loc, register=register, business=business, name=name:
                    TP.default_greeting(business, name, register, locale=loc),
                ))
                cases.append(Case(
                    f"greeting.variants_identity[{loc},{register},{business!r},{name!r}]",
                    lambda loc=loc, register=register, business=business, name=name:
                    repr(TP.greeting_variants_for_identity(
                        business, name, register, locale=loc)),
                ))
            cases.append(Case(
                f"greeting.variants_explicit[{loc},{register}]",
                lambda loc=loc, register=register: repr(
                    TP.greeting_variants_for_identity(
                        "Villa Demo", "Rina", register, explicit="Halo!", locale=loc)),
            ))

    for loc in ("en", "id"):
        cases.append(Case(
            f"greeting.variants_tenant[{loc}]",
            lambda loc=loc: repr(TP.greeting_variants_for_tenant(
                {"agent_name": "Sari", "business_name": "Warung Sari",
                 "address_register": "kak", "greeting": ""}, locale=loc)),
        ))
        cases.append(Case(
            f"greeting.variants_tenant_explicit[{loc}]",
            lambda loc=loc: repr(TP.greeting_variants_for_tenant(
                {"greeting": "Halo, Warung Sari."}, locale=loc)),
        ))
        cases.append(Case(
            f"greeting.variants_tenant_none[{loc}]",
            lambda loc=loc: repr(TP.greeting_variants_for_tenant(None, locale=loc)),
        ))
        cases.append(Case(
            f"greeting.variants_kb[{loc}]",
            lambda loc=loc: repr(TP.greeting_variants_from_kb_identity(locale=loc)),
        ))
        cases.append(Case(
            f"greeting.from_kb[{loc}]",
            lambda loc=loc: repr(TP.greeting_from_kb_identity(locale=loc)),
        ))
        for cfg in (
            {},
            {"greeting": "Halo! Saya {agent_name}."},
            {"agent_name": "Sari", "address_register": "netral"},
            {"greeting": "Halo dari bisnis kami."},
        ):
            cases.append(Case(
                f"greeting.build_tenant[{loc},{cfg}]",
                lambda loc=loc, cfg=cfg: TP.build_tenant_greeting(
                    cfg, "Warung Sari", "Sari", locale=loc),
            ))

    for name in ("PT Villa Demo, S.Pd.", "  villa  bali .co.id ", "Villa Demo — Bali",
                 "CV Acai Queen", "", None, 42):
        cases.append(Case(
            f"greeting.business_name[{name!r}]",
            lambda name=name: TP.business_name_for_speech(name),
        ))
    for text, name in (("Halo {agent_name}!", "Sari"), ("Halo {agent_name}!", ""),
                       ("{agent_name} dan {business_name}", "Sari"), ("", "Sari"), (None, "x")):
        cases.append(Case(
            f"greeting.apply_agent_name[{text!r},{name!r}]",
            lambda text=text, name=name: repr(TP.apply_agent_name(text, name)),
        ))
    for cfg, persona in (({}, None), ({"agent_name": "Sari"}, "Dewi"),
                         ({"agent_name": "Sari"}, ""), (None, None), ({}, "Asisten")):
        cases.append(Case(
            f"greeting.resolve_agent_name[{cfg},{persona!r}]",
            lambda cfg=cfg, persona=persona: TP.resolve_agent_name(cfg, persona),
        ))

    return cases


def _workflow_cases() -> list[Case]:
    from src.prompts import tenant_prompt as TP

    cases: list[Case] = []

    for loc in ("en", "id"):
        for wf in (
            None,
            {},
            {"intents": {"faq": False}},
            {"intents": {"faq": False, "reservation": False, "escalation": False}},
            {"intents": {"faq": True}},
            {"fallback": "offer_staff"},
            {"fallback": "bogus"},
            {"closing": "Sampai jumpa."},
            {"closing": "   "},
            {"intents": {"faq": False}, "fallback": "offer_staff", "closing": "Bye."},
        ):
            cases.append(Case(
                f"workflow.sections[{loc},{wf}]",
                lambda loc=loc, wf=wf: repr(TP._render_workflow_sections(wf, loc)),
            ))

    for idx, (cfg, wf, loc) in enumerate((
        ({"flow": _flow_config()}, None, "en"),
        ({"flow": _flow_config()}, {"closing": "Bye."}, "en"),
        ({}, {"closing": "Bye."}, "en"),
        ({"flow": {"needs": []}}, None, "en"),
        ({"flow": {"needs": [{"name": "x"}]}}, None, "en"),
        ({"flow": _flow_config()}, None, "id"),
    )):
        cases.append(Case(
            f"workflow.flow_sections[{idx},{loc},{bool(wf)}]",
            lambda cfg=cfg, wf=wf, loc=loc: repr(TP._render_flow_sections(
                cfg, wf, vertical="restaurant", agent_name="Sari",
                tenant_name="Warung Sari", locale=loc)),
        ))

    for cfg in (None, {}, {"flow": None}, {"flow": {}}, {"flow": {"needs": []}},
                {"flow": {"needs": [{"name": "x"}]}}, []):
        cases.append(Case(
            f"workflow.tenant_has_flow[{cfg}]",
            lambda cfg=cfg: repr(TP.tenant_has_flow(cfg)),
        ))

    for vertical in (None, "", "restaurant", "villa", "no-such", "hospitality"):
        for loc in ("en", "id"):
            cases.append(Case(
                f"workflow.vertical_label[{vertical},{loc}]",
                lambda vertical=vertical, loc=loc: TP._vertical_label(vertical, loc),
            ))

    return cases


def _composition_cases() -> list[Case]:
    from src.prompts.composition import compose_contoh_dialog

    cases = []
    for tenant, glob, budget, mandatory in (
        (None, None, 1600, False),
        ("T", None, 1600, False),
        (None, "G", 1600, False),
        ("T", "G", 1600, False),
        ("T" * 100, "G" * 100, 1600, True),
        ("T" * 2000, "G" * 100, 1600, True),
        ("T\n" * 900, "G", 1600, True),
        ("T", "G", 3, False),
    ):
        cases.append(Case(
            f"composition.contoh[{len(tenant or '')},{len(glob or '')},{budget},{mandatory}]",
            lambda tenant=tenant, glob=glob, budget=budget, mandatory=mandatory: repr(
                compose_contoh_dialog(tenant, glob, budget=budget,
                                      global_mandatory=mandatory)),
        ))
    return cases


def all_cases() -> list[Case]:
    """Every golden case, in a stable order."""
    return [
        *_template_cases(),
        *_section_cases(),
        *_draft_cases(),
        *_system_prompt_cases(),
        *_tenant_prompt_cases(),
        *_greeting_cases(),
        *_workflow_cases(),
        *_composition_cases(),
    ]


def render_all() -> dict[str, dict[str, object]]:
    """Render every case and return ``{case_id: {sha256, length}}``."""
    out: dict[str, dict[str, object]] = {}
    cases = all_cases()
    ids = [case.case_id for case in cases]
    if len(ids) != len(set(ids)):
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        raise AssertionError(f"duplicate golden case ids: {duplicates}")
    with frozen_clock():
        for case in cases:
            with env_scope(case.env), markup_scope(case.markup):
                text = _result(case.fn)
            out[case.case_id] = {"sha256": sha256_text(text), "length": len(text)}
    return out
