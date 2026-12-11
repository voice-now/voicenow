"""Call objective: the TUJUAN_PANGGILAN block from a vertical profile.

Produces the objective/rules lines when a vertical is pinned (env or contextvar)
and its profile declares a ``call_goal``; returns ``None`` with no pinned
vertical or unreadable profile so the section is skipped. ``mode="s2s"`` drops
the long ``output_id`` line.
"""

from __future__ import annotations

from typing import Callable

from src.prompts.locales import normalize_locale


def goal_text_for_locale(goal: dict, locale: str | None = None) -> tuple[str, list[str]]:
    """Pick the ``output``/``rules`` rows of a profile ``call_goal`` for a locale.

    ``output_id``/``rules_id`` are the tuned Indonesian playbook; the profiles
    ship English mirrors as ``output_en``/``rules_en``. English falls back to the
    Indonesian row only when a profile has no English row yet (so the section
    never disappears), and Indonesian always renders the stored ``*_id`` text.
    """
    loc = normalize_locale(locale)
    if loc == "en":
        output = str(goal.get("output_en") or goal.get("output_id") or "").strip()
        raw_rules = goal.get("rules_en")
        if not isinstance(raw_rules, list):
            raw_rules = goal.get("rules_id")
    else:
        output = str(goal.get("output_id") or "").strip()
        raw_rules = goal.get("rules_id")
    rules = [r.strip() for r in (raw_rules or []) if isinstance(r, str) and r.strip()]
    return output, rules


def _render_goal(mode: str = "legacy", locale: str | None = None) -> str | None:
    """BT-04: section TUJUAN_PANGGILAN dari call_goal profil vertical.

    Hanya dirender bila vertical di-pin server (contextvar/env — container
    tenant & call tenant in-process). Tanpa pin / profil tidak bisa dimuat →
    None → section di-skip build_system_prompt → byte-identik dengan perilaku
    lama (demo/eval tak tersentuh).

    HUM-06 (§6.4 anggaran): varian S2S hanya memuat `rules_id` (jenis
    permintaan + detail inti + batasan) — `output_id` yang panjang dilewati
    karena isinya berulang di rules; legacy tetap byte-identik.

    English-first: the English prompt reads ``output_en``/``rules_en`` and the
    Indonesian prompt keeps ``output_id``/``rules_id`` (see
    :func:`goal_text_for_locale`).
    """
    import os

    try:
        vertical = os.environ.get("TENANT_VERTICAL") or None
        if not vertical:
            from src.booking import pinned_vertical

            vertical = pinned_vertical()
        if not vertical:
            return None
        from src.booking import load_profile

        prof = load_profile(vertical)
    except Exception:
        return None
    goal = prof.get("call_goal") if isinstance(prof.get("call_goal"), dict) else {}
    output, rules = goal_text_for_locale(goal, locale)
    if mode == "s2s":
        return "\n".join(f"- {r}" for r in rules) if rules else None
    if not output:
        return None
    lines = [output]
    for r in rules:
        lines.append(f"- {r}")
    return "\n".join(lines)


_GOAL_FN: Callable[[], str | None] = _render_goal
