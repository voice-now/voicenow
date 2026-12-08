"""Call objective: the TUJUAN_PANGGILAN block from a vertical profile.

Produces the objective/rules lines when a vertical is pinned (env or contextvar)
and its profile declares a ``call_goal``; returns ``None`` with no pinned
vertical or unreadable profile so the section is skipped. ``mode="s2s"`` drops
the long ``output_id`` line.
"""

from __future__ import annotations

from typing import Callable

def _render_goal(mode: str = "legacy") -> str | None:
    """BT-04: section TUJUAN_PANGGILAN dari call_goal profil vertical.

    Hanya dirender bila vertical di-pin server (contextvar/env — container
    tenant & call tenant in-process). Tanpa pin / profil tidak bisa dimuat →
    None → section di-skip build_system_prompt → byte-identik dengan perilaku
    lama (demo/eval tak tersentuh).

    HUM-06 (§6.4 anggaran): varian S2S hanya memuat `rules_id` (jenis
    permintaan + detail inti + batasan) — `output_id` yang panjang dilewati
    karena isinya berulang di rules; legacy tetap byte-identik.
    """
    # TODO(en): `call_goal.output_id`/`rules_id` are Indonesian data from
    # data/profiles/*.yaml; translating them is a content change, not a template
    # change, so both locales render the stored text as-is.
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
    output = str(goal.get("output_id") or "").strip()
    rules = [r.strip() for r in (goal.get("rules_id") or []) if isinstance(r, str) and r.strip()]
    if mode == "s2s":
        return "\n".join(f"- {r}" for r in rules) if rules else None
    if not output:
        return None
    lines = [output]
    for r in rules:
        lines.append(f"- {r}")
    return "\n".join(lines)


_GOAL_FN: Callable[[], str | None] = _render_goal
