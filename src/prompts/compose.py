"""Compose a system prompt from the ordered section registry.

``build_system_prompt`` decides which sections are selected for an intent and
prompt mode, renders each one through the block modules, and substitutes the
identity tokens once at the end. The inputs that change the output are
``intent``, ``mode`` (legacy/s2s), ``locale``, the demo flags, and the
persona/tone/tool overrides.

The old monolithic body is split into named decisions: option resolution,
section ordering, name selection, renderer table, demo content, standard
section rendering and token substitution.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Callable

from src.prompts import knowledge
from src.prompts.blocks.address import PERSONALITY_BLOCKS, personality_block
from src.prompts.blocks.business_info import (
    BUSINESS_INFO_LABELS,
    _render_info_inti,
)
from src.prompts.blocks.capture import (
    _COLLECT_LABELS,
    _COLLECT_TEMPLATES,
    konfirmasi_rules,
)
from src.prompts.blocks.demo import (
    _demo_sales_section,
    _effective_persona,
    render_objections,
)
from src.prompts.blocks.examples import (
    _render_contoh_dialog,
    contoh_dialog_s2s,
    render_contoh_dialog,
)
from src.prompts.blocks.flow import _render_flow_sections, tenant_has_flow
from src.prompts.blocks.greeting import (
    GREETING_HEAD,
    S2S_GREETING_LINE,
    apply_agent_name,
    resolve_agent_name,
)
from src.prompts.blocks.guardrails import (
    _AFTER_HOURS_LINES,
    _HUMAN_REQUEST_LINES,
    _RETRIEVAL_RULES,
    _UNSURE_LINES,
)
from src.prompts.blocks.kb_identity import (
    _kb_address,
    _kb_agent_name,
    _kb_business_name,
    _kb_location,
)
from src.prompts.blocks.objective import _render_goal, goal_text_for_locale
from src.prompts.blocks.persona import (
    EXTRA_PERSONA_HEAD,
    _render_persona,
    agent_name_s2s,
    persona_template,
    staff_persona_s2s,
    strip_location_clause,
)
from src.prompts.blocks.speech import (
    _render_angka,
    _render_bicara,
    angka_rules,
    bahasa_rules,
    bicara_rules,
    markup_rules,
    situasi_rules,
)
from src.prompts.blocks.time import _render_tanggal_s2s, _render_waktu
from src.prompts.blocks.tools import _build_tools_section
from src.prompts.blocks.workflow import _render_workflow_sections
from src.prompts.composition import compose_contoh_dialog
from src.prompts.context_blocks import context_block
from src.prompts.intent_router import select_sections
from src.prompts.locales import normalize_locale

_BICARA_FN: Callable[[], str] = _render_bicara
_BAHASA_FN: Callable[[], str] = lambda: bahasa_rules()  # varian legacy (default)
_SITUASI_FN: Callable[[], str] = lambda: situasi_rules(_kb_address())
_CONTOH_DIALOG_FN: Callable[[], str] = _render_contoh_dialog
_KONFIRMASI_FN: Callable[[], str] = lambda: konfirmasi_rules(_kb_address())
_ANGKA_FN: Callable[[], str] = lambda: angka_rules()
_WAKTU_FN: Callable[[], str] = lambda: _render_waktu()

SECTIONS: list[tuple[str, Callable[[], str]]] = [
    ("PERSONA", _render_persona),
    # CTX-03: demo entry context — renders None when demo_context is absent
    # (skip, same pattern as TUJUAN_PANGGILAN); the real content is injected by
    # build_system_prompt.
    ("KONTEKS_PANGGILAN", lambda: None),
    ("TUJUAN_PANGGILAN", _render_goal),  # BT-04: None -> skipped (no pinned vertical)
    ("ATURAN_BICARA", _BICARA_FN),
    ("BAHASA", _BAHASA_FN),
    ("SITUASI", _SITUASI_FN),
    ("CONTOH_DIALOG", _CONTOH_DIALOG_FN),
    ("KONFIRMASI", _KONFIRMASI_FN),
    ("ANGKA", _ANGKA_FN),
    ("WAKTU", _WAKTU_FN),
    ("PENAWARAN", lambda: knowledge.render_section("offerings")),
    ("KEBIJAKAN", lambda: knowledge.render_section("policies")),
    ("FAQ", lambda: knowledge.render_section("faq")),
    # DEMO-KB-LEGAL: legal policies (terms/privacy/refund) and payment.
    ("LEGAL", lambda: knowledge.render_section("legal")),
    ("PEMBAYARAN", lambda: knowledge.render_section("payment")),
    ("TOOL", _build_tools_section),
]

# HUM-06 (§6.4): sections that exist ONLY in the S2S variant. Deliberately
# outside SECTIONS so the public section list (/api/knowledge -> preview chips)
# does not change; the legacy/demo variants never see these.
_S2S_ONLY_SECTIONS: dict[str, Callable[[], str]] = {
    "INFO_INTI": _render_info_inti,
    # Task 10: S2S date line — S2S drops the legacy WAKTU section, so the date
    # is injected here (exactly once, not appended per turn).
    "TANGGAL": lambda: _render_tanggal_s2s(),
}

# HUM-06 (§6.4): section order for the S2S variant, rendered by the SAME
# builder (`build_system_prompt(mode="s2s")`), not a second prompt system.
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

_MODE_SECTIONS: dict[str, Callable[[str, str], str]] = {
    # PERSONA: the persona_override/tone branch in build_system_prompt wins; outside
    # that, the S2S variant uses the staff shape + voice-aligned name (§6.1/§6.4).
    "PERSONA": lambda mode, locale: _render_persona(mode=mode, locale=locale),
    "TUJUAN_PANGGILAN": lambda mode, locale: _render_goal(mode, locale),
    "ATURAN_BICARA": _render_bicara,
    "BAHASA": lambda mode, locale: bahasa_rules(mode, locale=locale),
    "SITUASI": lambda mode, locale: situasi_rules(_kb_address(), locale=locale),
    "KONFIRMASI": lambda mode, locale: konfirmasi_rules(_kb_address(), mode=mode, locale=locale),
    "ANGKA": _render_angka,
    "CONTOH_DIALOG": _render_contoh_dialog,
    # TOOL: the `_tools is not None` branch in build_system_prompt handles
    # allowed_tools; this lambda renders TOOL without a filter (mode-aware).
    "TOOL": lambda mode, locale: _build_tools_section(mode=mode, locale=locale),
}


def selected_section_names(intent: str = "default") -> list[str]:
    """Section names rendered for ``intent``, in ``SECTIONS`` order.

    Used by the /knowledge preview and by tests. An unknown intent falls back to
    the router's default set, so the result is never empty.
    """
    selected = set(select_sections(intent))
    return [name for name, _ in SECTIONS if name in selected]


@dataclass(frozen=True)
class _Options:
    """Normalised inputs of one prompt build."""

    intent: str
    loc: str
    demo_locale: str
    tone: str | None
    persona: str | None
    tools: list[str] | None
    agent_name: str | None
    demo_context: str | None
    mode: str
    call_id: str | None
    demo: bool


def _resolve_options(
    *,
    intent: str,
    persona_override: str | None,
    tone: str | None,
    allowed_tools: list[str] | None,
    demo_context: str | None,
    demo_locale: str | None,
    agent_name: str | None,
    mode: str,
    call_id: str | None,
    demo: bool,
    locale: str,
) -> _Options:
    """Normalise build inputs; validates ``tone`` and trims authored text."""
    loc = normalize_locale(locale)
    demo_loc = normalize_locale(demo_locale) if demo_locale is not None else loc
    valid_tone = tone.strip() if isinstance(tone, str) and tone.strip() else None
    if valid_tone is not None and valid_tone not in PERSONALITY_BLOCKS:
        raise ValueError(
            f"tone tidak valid: {tone!r} — pilih dari {sorted(PERSONALITY_BLOCKS)}"
        )
    persona = (
        persona_override.strip()
        if isinstance(persona_override, str) and persona_override.strip()
        else None
    )
    if demo:
        persona = _effective_persona(persona)
    return _Options(
        intent=intent,
        loc=loc,
        demo_locale=demo_loc,
        tone=valid_tone,
        persona=persona,
        tools=allowed_tools if isinstance(allowed_tools, list) else None,
        agent_name=agent_name,
        demo_context=demo_context,
        mode=mode,
        call_id=call_id,
        demo=demo,
    )


def _section_order(mode: str, demo: bool) -> tuple[str, ...]:
    """Ordered section names; demo inserts its own context/objection sections."""
    order = _S2S_SECTIONS if mode == "s2s" else tuple(name for name, _ in SECTIONS)
    if not demo:
        return order
    if mode == "s2s":
        order = ("PERSONA", "KONTEKS_PANGGILAN", *order[1:])
    anchor = "INFO_INTI" if "INFO_INTI" in order else order[0]
    at = order.index(anchor) + 1
    return (*order[:at], "JAWAB_KERAGUAN", *order[at:])


def _selected_names(order: tuple[str, ...], intent: str, mode: str, demo: bool) -> set[str]:
    """Names that survive selection for this build (all of them in S2S mode)."""
    names = set(order) if mode == "s2s" else set(select_sections(intent))
    if demo:
        names.add("JAWAB_KERAGUAN")
    return names


def _renderer_table(call_id: str | None, loc: str) -> dict[str, Callable[[], str]]:
    """Default renderers plus the per-call KONFIRMASI close-variant picker."""
    renderers = {**dict(SECTIONS), **_S2S_ONLY_SECTIONS}
    # INFO INTI labels follow the prompt locale (not only the S2S section name).
    renderers["INFO_INTI"] = lambda: _render_info_inti(loc)
    renderers["TANGGAL"] = lambda: _render_tanggal_s2s(locale=loc)
    if call_id:
        renderers["KONFIRMASI"] = lambda: konfirmasi_rules(
            _kb_address(), call_id=call_id, locale=loc,
        )
    return renderers


def _demo_info_inti(locale: str) -> str:
    """Demo INFO_INTI: product identity + facts, without static offering claims."""
    ident = knowledge.identity()
    label = "Business: " if locale == "en" else "Bisnis: "
    content = label + str(ident.get("name") or "Voice Now")
    description = str(ident.get("description") or "").strip()
    if description:
        about = "About the product and benefits: " if locale == "en" else "Tentang produk dan manfaat: "
        content += "\n" + about + description
    return content + "\n" + knowledge.render_info_inti({"identity": ident}, locale)


def _demo_context(context: str, locale: str) -> str:
    """Entry-context block for the demo agent plus the starting-language line."""
    content = context_block(context or "hero", locale)
    note = (
        "Bahasa awal: English; follow the caller's language each turn."
        if locale == "en"
        else "Bahasa awal: Bahasa Indonesia; ikuti bahasa penelepon setiap giliran."
    )
    return content + "\n" + note


_DEMO_SKIP_SECTIONS = frozenset({"PENAWARAN", "KEBIJAKAN", "FAQ", "PEMBAYARAN"})
_DEMO_SALES_SECTIONS = frozenset({"ATURAN_BICARA", "KONFIRMASI", "TOOL", "CONTOH_DIALOG"})


def _demo_content(name: str, opts: _Options) -> tuple[bool, str | None]:
    """Demo-specific content for ``name``; ``(handled, content)``.

    ``handled=True, content=None`` means the section is intentionally skipped in
    demo mode (no provenance row, matching the pre-refactor behaviour).
    """
    if not opts.demo:
        return False, None
    if name in _DEMO_SKIP_SECTIONS:
        return True, None
    if name == "INFO_INTI":
        return True, _demo_info_inti(opts.demo_locale)
    if name in _DEMO_SALES_SECTIONS:
        return True, _demo_sales_section(name, opts.demo_locale, opts.tools)
    if name == "JAWAB_KERAGUAN":
        return True, render_objections(knowledge.load_yaml(), opts.demo_locale)
    if name == "KONTEKS_PANGGILAN":
        return True, _demo_context(opts.demo_context or "hero", opts.demo_locale)
    return False, None


def _render_standard(
    name: str,
    opts: _Options,
    renderers: dict[str, Callable[[], str]],
) -> str | None:
    """Render a non-demo section, honouring the per-build overrides."""
    if name == "PERSONA" and (opts.persona is not None or opts.tone is not None):
        # Demo persona composition: authored text overrides the section; with no
        # authored text, render the KB identity without its personality block
        # (the explicit tone replaces it).
        content = (
            opts.persona
            if opts.persona is not None
            else _render_persona(
                personality_override="", mode=opts.mode, agent_name=opts.agent_name, locale=opts.loc,
            )
        )
        if opts.tone is not None:
            content = content + "\n" + personality_block(opts.tone, _kb_address(), locale=opts.loc)
        return content
    if name == "PERSONA" and isinstance(opts.agent_name, str) and opts.agent_name.strip():
        return _render_persona(mode=opts.mode, agent_name=opts.agent_name, locale=opts.loc)
    if name == "TOOL" and opts.tools is not None:
        return _build_tools_section(allowed=opts.tools, mode=opts.mode, locale=opts.loc)
    if name == "KONTEKS_PANGGILAN" and opts.demo_context is not None:
        # CTX-03: canned enum block — the client never sends free text.
        return context_block(opts.demo_context, opts.demo_locale)
    if name in _MODE_SECTIONS:
        return _MODE_SECTIONS[name](opts.mode, opts.loc)
    if name == "WAKTU":
        return _render_waktu(opts.loc)
    render = renderers.get(name)
    return render() if render is not None else None


def _section_record(
    name: str,
    opts: _Options,
    renderers: dict[str, Callable[[], str]],
) -> tuple[str | None, str] | None:
    """Render one section as ``(content, source)``; ``None`` = skip silently.

    Render failures never leak exception text into the prompt: the section gets
    a generic marker and the structured reason goes to provenance.
    """
    handled, demo_content = _demo_content(name, opts)
    if handled:
        return None if demo_content is None else (demo_content, "demo")
    source = "demo" if opts.demo else ("global" if name in _MODE_SECTIONS else "kb")
    try:
        content = _render_standard(name, opts, renderers)
    except Exception as exc:  # noqa: BLE001 - one bad section must not break the prompt
        print(f"[prompts] section {name} gagal dirender: {type(exc).__name__}", file=sys.stderr)
        from src import prompt_provenance as provenance

        provenance.record(name, "error", "render_failed")
        return "(section gagal dirender)", source
    return (content or None), source


def _substitute_identity_tokens(prompt: str, agent_name: str | None, mode: str) -> str:
    """Fill ``{agent_name}``/``{business_name}``/``{location}`` exactly once.

    Runs for every build so an authored or KB-supplied token never leaks raw;
    a missing location also removes the " in {location}" clause that would
    otherwise leave a dangling preposition (NR-08 parity).
    """
    prompt = apply_agent_name(prompt, (agent_name or "").strip() or _kb_agent_name(mode))
    business_name = _kb_business_name()
    if business_name:
        prompt = prompt.replace("{business_name}", business_name)
    location = _kb_location()
    if location:
        prompt = prompt.replace("{location}", location)
    else:
        prompt = prompt.replace(" di {location}", "")
        prompt = prompt.replace(" in {location}", "").replace("{location}", "")
    return prompt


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
    """Concatenate the selected sections as ``## NAME`` blocks.

    ``intent`` picks the section set (``"default"`` renders everything);
    ``mode="s2s"`` switches to the slim S2S section list; ``demo`` swaps in
    marketing guidance and entry context; ``persona_override``/``tone`` replace
    the PERSONA content; ``allowed_tools`` filters TOOL; ``locale`` selects the
    language and ``demo_locale`` the demo blocks' language. An invalid ``tone``
    raises ``ValueError``. There is no cache: the clock section must re-render
    per call.
    """
    opts = _resolve_options(
        intent=intent,
        persona_override=persona_override,
        tone=tone,
        allowed_tools=allowed_tools,
        demo_context=demo_context,
        demo_locale=demo_locale,
        agent_name=agent_name,
        mode=mode,
        call_id=call_id,
        demo=demo,
        locale=locale,
    )
    from src import prompt_provenance as provenance

    provenance.start(opts.mode, "sections")
    order = _section_order(opts.mode, opts.demo)
    names = _selected_names(order, opts.intent, opts.mode, opts.demo)
    renderers = _renderer_table(opts.call_id, opts.loc)
    parts: list[str] = []
    for name in order:
        if name not in names:
            continue
        rendered = _section_record(name, opts, renderers)
        if rendered is None:
            continue
        content, source = rendered
        if not content:
            provenance.record(name, source, "kosong_dilewati")
            continue
        provenance.record(name, source)
        parts.append(f"## {name}\n{content}")
    return _substitute_identity_tokens("\n\n".join(parts), opts.agent_name, opts.mode)


# --------------------------------------------------------------------------- #
# Tenant prompt: agent_config-driven system prompt
# --------------------------------------------------------------------------- #

# Fallback location phrase when the tenant has no address.
_TENANT_LOCATION_FALLBACK: dict[str, str] = {
    "en": "our business",
    "id": "bisnis kami",
}


def _clean_exemplars(raw) -> dict[str, str] | None:
    """Keep only non-empty ``id``/``en`` exemplar strings; ``None`` if empty."""
    if not isinstance(raw, dict):
        return None
    cleaned = {
        key: value
        for key, value in raw.items()
        if key in ("id", "en") and isinstance(value, str) and value.strip()
    }
    return cleaned or None


def _load_vertical_profile(vertical: str, loc: str) -> tuple[str | None, dict, dict[str, str] | None]:
    """Read persona template, call goal and exemplars from a vertical profile.

    A missing/broken profile is recorded in provenance and degrades to the
    generic persona instead of failing the build. ``persona_template`` is the
    tuned Indonesian text and ``persona_template_en`` its English mirror; a
    profile without the requested row yields ``None`` so the caller keeps the
    locale's generic template.
    """
    from src import prompt_provenance as provenance

    try:
        from src.booking import load_profile

        profile = load_profile(vertical)
        if not profile:
            provenance.record("PROFIL", "fallback", "profil_tidak_ditemukan")
            profile = {}
        prompt_layer = profile.get("prompt_layer") or {}
        template = prompt_layer.get("persona_template_en" if loc == "en" else "persona_template")
        template = template if isinstance(template, str) and template.strip() else None
        goal = profile.get("call_goal") if isinstance(profile.get("call_goal"), dict) else {}
        return template, goal, _clean_exemplars(prompt_layer.get("exemplars"))
    except Exception:  # noqa: BLE001 - a broken profile must not kill the prompt
        provenance.record("PROFIL", "fallback", "profil_tidak_tersedia")
        return None, {}, None


def _resolve_tenant_persona(
    cfg: dict, vertical: str | None, loc: str,
) -> tuple[str, dict, dict[str, str] | None]:
    """Pick the persona template, call goal and exemplars for this tenant.

    The vertical profile supplies defaults; tenant-owned exemplars win over the
    profile's examples (same precedence as the KB provisioning renderer).
    """
    template = persona_template(loc)
    goal: dict = {}
    exemplars: dict[str, str] | None = None
    if vertical:
        profile_template, goal, exemplars = _load_vertical_profile(vertical, loc)
        if profile_template:
            template = profile_template
    own_exemplars = _clean_exemplars(cfg.get("exemplars"))
    if own_exemplars:
        exemplars = own_exemplars
    return template, goal, exemplars


def _build_tenant_persona(
    cfg: dict,
    template: str,
    agent_name: str,
    business_name: str,
    location: str,
    mode: str,
    loc: str,
) -> tuple[str, str]:
    """Render the PERSONA text; returns ``(text, spoken_agent_name)``.

    ``mode="s2s"`` swaps in the staff shape and the voice-aligned name and drops
    the personality block; an address-less tenant loses the location clause.
    """
    has_address = bool(str(cfg.get("address") or "").strip())
    if not has_address:
        template = strip_location_clause(template, loc)
    if mode == "s2s":
        agent_name = agent_name_s2s(agent_name, business_name)
        template = staff_persona_s2s(loc)
        if not has_address:
            template = strip_location_clause(template, loc)
    persona = template.format(
        agent_name=agent_name, business_name=business_name, location=location,
    )
    register = cfg.get("address_register") or "profesional"
    personality = cfg.get("personality")
    if mode != "s2s" and isinstance(personality, str) and personality in PERSONALITY_BLOCKS:
        persona += "\n" + personality_block(personality, register, locale=loc)
    extra_persona = cfg.get("persona")
    if isinstance(extra_persona, str) and extra_persona.strip():
        head = EXTRA_PERSONA_HEAD[loc]
        persona += f"\n{head}{apply_agent_name(extra_persona.strip(), agent_name)}"
    return persona, agent_name


def _tenant_base_parts(
    persona: str, register: str, mode: str, call_id: str | None, loc: str,
) -> list[str]:
    """The always-rendered tenant sections: persona, speech, language, capture."""
    from src.prompts.tts import tts_markup_allowed

    markup = tts_markup_allowed() and mode != "s2s"
    return [
        f"## PERSONA\n{persona}",
        "## ATURAN_BICARA\n" + bicara_rules(register, markup=markup, mode=mode, locale=loc)
        + (f"\n{markup_rules(loc)}" if markup else ""),
        f"## BAHASA\n{bahasa_rules(mode, locale=loc)}",
        f"## SITUASI\n{situasi_rules(register, locale=loc)}",
        f"## KONFIRMASI\n{konfirmasi_rules(register, mode=mode, call_id=call_id, locale=loc)}",
        f"## ANGKA\n{angka_rules(loc)}",
    ]


def _tenant_goal_section(goal: dict, loc: str) -> str | None:
    """TUJUAN_PANGGILAN block from a profile ``call_goal``; ``None`` when absent."""
    output, rules = goal_text_for_locale(goal, loc)
    if not output:
        return None
    lines = [f"- {output}"]
    for rule in rules:
        lines.append(f"- {rule}")
    return "## TUJUAN_PANGGILAN\n" + "\n".join(lines)


def _tenant_examples_section(
    exemplars: dict[str, str] | None, mode: str, loc: str,
) -> str | None:
    """CONTOH_DIALOG block, budgeted by the shared composer; ``None`` when empty."""
    if not exemplars:
        return None
    rendered = render_contoh_dialog(exemplars, mode=mode, locale=loc)
    if not rendered:
        return None
    text, decisions = compose_contoh_dialog(
        rendered, contoh_dialog_s2s(loc) if mode == "s2s" else None,
        global_mandatory=(mode == "s2s"),
    )
    if not text:
        return None
    from src import prompt_provenance as provenance

    provenance.record(
        "CONTOH_DIALOG", "kb",
        "; ".join(
            f"{decision['name']}={'ikut' if decision['included'] else 'skip'}"
            + (f" ({decision['reason']})" if decision.get("reason") else "")
            for decision in decisions
        ),
    )
    return "## CONTOH_DIALOG\n" + text


def _tenant_kb_basic(cfg: dict) -> dict:
    """Narrow ``agent_config.kb_basic`` to a dict (anything else is empty)."""
    raw = cfg.get("kb_basic")
    return raw if isinstance(raw, dict) else {}


def _tenant_business_info_section(cfg: dict, loc: str) -> str | None:
    """INFO_DASAR_BISNIS block from description/hours/services.

    Includes the closed-days note next to the opening hours. ``None`` when the
    tenant supplied none of the three fields.
    """
    kb = _tenant_kb_basic(cfg)
    hours = str(kb.get("business_hours") or "").strip()
    services = str(kb.get("services") or "").strip()
    about = str(cfg.get("description") or "").strip()
    if not (hours or services or about):
        return None
    labels = BUSINESS_INFO_LABELS[loc]
    lines = ["## INFO_DASAR_BISNIS"]
    if about:
        lines.append(f"- {labels['about']}: {about}")
    if hours:
        from src.prompts.hours import closed_days_note

        note = closed_days_note(hours, loc)
        lines.append(f"- {labels['hours']}: {hours}" + (f" ({note})" if note else ""))
    if services:
        lines.append(f"- {labels['services']}: {services}")
    return "\n".join(lines)


def _tenant_collect_section(rules: dict, loc: str) -> str | None:
    """DATA_DICATAT block: only the enabled fields the caller mentions."""
    collect = rules.get("collect")
    if not isinstance(collect, dict):
        return None
    wanted = [
        label
        for key, label in _COLLECT_LABELS[loc]
        if collect.get(key) is True and key != "phone"
    ]
    if not wanted:
        return None
    head, tail = _COLLECT_TEMPLATES[loc]
    return head + ", ".join(wanted) + tail


def _tenant_escalation_section(rules: dict, loc: str) -> str | None:
    """ATURAN_ESKALASI block for the configured unsure/human-request policy."""
    lines = []
    unsure = _UNSURE_LINES[loc].get(
        rules.get("unsure") if isinstance(rules.get("unsure"), str) else ""
    )
    if unsure:
        lines.append(unsure)
    human = _HUMAN_REQUEST_LINES[loc].get(
        rules.get("human_request") if isinstance(rules.get("human_request"), str) else ""
    )
    if human:
        lines.append(human)
    return "## ATURAN_ESKALASI\n" + "\n".join(lines) if lines else None


def _tenant_after_hours_section(rules: dict, hours: str, loc: str) -> str | None:
    """LUAR_JAM_OPERASIONAL block, only when the hours evaluator says closed.

    ``NFX_NOW_ISO`` injects the clock for tests; an open or unknown state keeps
    the previous fail-open behaviour (no section).
    """
    after = _AFTER_HOURS_LINES[loc].get(
        rules.get("after_hours") if isinstance(rules.get("after_hours"), str) else ""
    )
    if not after:
        return None
    try:
        from src.prompts.hours import evaluate_hours

        now_test = os.environ.get("NFX_NOW_ISO")
        now_dt = None
        if now_test:
            from datetime import datetime as _dt

            now_dt = _dt.fromisoformat(now_test)
        if evaluate_hours(hours, now_dt) == "closed":
            return "## LUAR_JAM_OPERASIONAL\n" + after
    except Exception:  # noqa: BLE001 - hours evaluation is best-effort
        pass
    return None


def _tenant_rule_sections(rules: dict, hours: str, loc: str) -> list[str]:
    """All ``rules``-driven sections that apply for this tenant, in order."""
    sections = (
        _tenant_collect_section(rules, loc),
        _tenant_escalation_section(rules, loc),
        _tenant_after_hours_section(rules, hours, loc),
    )
    return [section for section in sections if section]


def _tenant_greeting_section(cfg: dict, mode: str, loc: str) -> str | None:
    """SAPAAN block: stored greeting, or the S2S already-greeted notice."""
    greeting = cfg.get("greeting")
    if isinstance(greeting, str) and greeting.strip():
        if mode == "s2s":
            return S2S_GREETING_LINE[loc]
        return f'## SAPAAN\n- {GREETING_HEAD[loc]} "{greeting.strip()}"'
    if mode == "s2s":
        return S2S_GREETING_LINE[loc]
    return None


def _tenant_workflow_config(cfg: dict, workflow_config: dict | None) -> dict | None:
    """Explicit workflow config, else the one embedded in ``agent_config``."""
    if isinstance(workflow_config, dict):
        return workflow_config
    embedded = cfg.get("workflow_config")
    return embedded if isinstance(embedded, dict) else None


def _substitute_tenant_tokens(
    prompt: str, agent_name: str, business_name: str, location: str,
) -> str:
    """Fill the tenant tokens once and drop a dangling location clause."""
    prompt = apply_agent_name(prompt, agent_name)
    prompt = prompt.replace("{business_name}", business_name).replace("{location}", location)
    return prompt.replace(" in {location}", "").replace(" di {location}", "")


def build_tenant_system_prompt(
    agent_config: dict,
    tenant_name: str,
    workflow_config: dict | None = None,
    vertical: str | None = None,
    persona_name: str | None = None,
    mode: str = "legacy",
    call_id: str | None = None,
    locale: str = "en",
) -> str:
    """System prompt for one tenant from ``agent_config`` (preview/test-call).

    ``mode="s2s"`` uses the S2S wording (no TTS markup, staff persona,
    per-turn language rule); ``mode="legacy"`` is byte-identical to the old
    behaviour. ``locale`` selects the instruction language. ``vertical`` pulls
    the persona template, call goal and exemplars from that profile, and tenant
    exemplars win over the profile's. ``workflow_config`` (or the embedded one)
    renders the legacy workflow sections unless the tenant has a published flow.
    """
    loc = normalize_locale(locale)
    cfg = agent_config if isinstance(agent_config, dict) else {}
    agent_name = resolve_agent_name(cfg, persona_name)
    business_name = str(tenant_name or "").strip() or agent_name
    location = str(cfg.get("address") or "").strip() or _TENANT_LOCATION_FALLBACK[loc]
    from src import prompt_provenance as provenance

    provenance.start(mode, "tenant")
    template, goal, exemplars = _resolve_tenant_persona(cfg, vertical, loc)
    persona, agent_name = _build_tenant_persona(
        cfg, template, agent_name, business_name, location, mode, loc,
    )
    register = cfg.get("address_register") or "profesional"
    parts = _tenant_base_parts(persona, register, mode, call_id, loc)
    goal_section = _tenant_goal_section(goal, loc)
    if goal_section:
        parts.append(goal_section)
    examples_section = _tenant_examples_section(exemplars, mode, loc)
    if examples_section:
        parts.append(examples_section)
    business_info = _tenant_business_info_section(cfg, loc)
    if business_info:
        parts.append(business_info)
    parts.append(_RETRIEVAL_RULES[loc])
    rules = cfg.get("rules")
    if isinstance(rules, dict):
        hours = str(_tenant_kb_basic(cfg).get("business_hours") or "").strip()
        parts.extend(_tenant_rule_sections(rules, hours, loc))
    greeting_section = _tenant_greeting_section(cfg, mode, loc)
    if greeting_section:
        parts.insert(0, greeting_section)
    wf = _tenant_workflow_config(cfg, workflow_config)
    # D-19 §4.2: one source. A tenant with a flow uses ALUR AGEN only; the
    # legacy intent/fallback/closing shape is for tenants without one.
    if not tenant_has_flow(cfg):
        parts.extend(_render_workflow_sections(wf, loc))
    parts.extend(_render_flow_sections(
        cfg, wf, vertical=vertical, agent_name=agent_name,
        tenant_name=tenant_name, locale=loc,
    ))
    return _substitute_tenant_tokens("\n\n".join(parts), agent_name, business_name, location)
