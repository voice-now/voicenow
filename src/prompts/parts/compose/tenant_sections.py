"""Tenant ``## SECTION`` renderers and ``build_tenant_system_prompt``.

Part of the :mod:`src.prompts.compose` split; the facade re-exports every name here.
"""
from __future__ import annotations

import os

from src.prompts.blocks.business_info import BUSINESS_INFO_LABELS
from src.prompts.blocks.capture import (
    _COLLECT_LABELS,
    _COLLECT_TEMPLATES,
    konfirmasi_rules,
)
from src.prompts.blocks.examples import contoh_dialog_s2s, render_contoh_dialog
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
from src.prompts.blocks.objective import goal_text_for_locale
from src.prompts.blocks.speech import (
    angka_rules,
    bahasa_rules,
    bicara_rules,
    markup_rules,
    situasi_rules,
)
from src.prompts.blocks.workflow import _render_workflow_sections
from src.prompts.parts.compose.tenant_persona import (
    _TENANT_LOCATION_FALLBACK,
    _build_tenant_persona,
    _resolve_tenant_persona,
)
from src.prompts.composition import compose_contoh_dialog
from src.prompts.locales import normalize_locale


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
    localize_labels: bool = False,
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
        tenant_name=tenant_name, locale=loc, localize_labels=localize_labels,
    ))
    return _substitute_tenant_tokens("\n\n".join(parts), agent_name, business_name, location)
