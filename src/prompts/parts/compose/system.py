"""System-prompt build: options, section order, selection and rendering.

Part of ``src/prompts/compose.py``; see ``src/_source_parts.py``.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Callable

from src.prompts import knowledge
from src.prompts.blocks.address import PERSONALITY_BLOCKS, personality_block
from src.prompts.blocks.business_info import _render_info_inti
from src.prompts.blocks.demo import (
    _demo_sales_section,
    _effective_persona,
    render_objections,
)
from src.prompts.blocks.greeting import apply_agent_name
from src.prompts.blocks.kb_identity import (
    _kb_address,
    _kb_agent_name,
    _kb_business_name,
    _kb_location,
)
from src.prompts.blocks.persona import _render_persona
from src.prompts.blocks.time import _render_tanggal_s2s, _render_waktu
from src.prompts.blocks.tools import _build_tools_section
from src.prompts.blocks.capture import konfirmasi_rules
from src.prompts.compose import (  # shared namespace: bound before this part
    _MODE_SECTIONS,
    _S2S_ONLY_SECTIONS,
    _S2S_SECTIONS,
    SECTIONS,
)
from src.prompts.context_blocks import context_block
from src.prompts.intent_router import select_sections
from src.prompts.locales import normalize_locale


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
