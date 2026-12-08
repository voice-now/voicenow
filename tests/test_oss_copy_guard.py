"""Guard: commercial SaaS copy must not creep back into ``src/``.

The open-source, self-hosted product has no plans, quotas, credits, trials or
signup funnels. This test scans every Python string and comment under ``src/``
for that vocabulary and fails with the exact file, line and match.

It reads tokens (``tokenize``) instead of raw lines so identifiers such as
``duration_minutes`` or ``usage_units`` are never flagged — only text that a
reader or a caller actually sees.

When a legitimate name has to stay, add it to :data:`ALLOWED` with the reason.
Do not widen the patterns to make a failure disappear.
"""

from __future__ import annotations

import re
import tokenize
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"

# Commercial vocabulary. Each pattern is a phrase a self-hosted deployment must
# never show, not a variable name.
BANNED: tuple[tuple[str, str], ...] = (
    ("signup-funnel", r"daftar-(?:trial|pro|bisnis)"),
    ("signup-funnel", r"/signup\?plan="),
    ("plan-name", r"\b(?:starter|enterprise)\b"),
    ("plan-name", r"\bpaket-(?:starter|pro|bisnis)\b"),
    ("plan-name", r"/tier-(?:starter|pro|business)\b"),
    ("plan-gate", r"\bplan_(?:code|intent|credits)\b"),
    ("plan-gate", r"\bper-plan\b"),
    ("trial", r"\btrial\b"),
    ("trial", r"uji coba"),
    ("credits", r"\bcredits?\b"),
    ("credits", r"\bkredit\b"),
    ("quota", r"\bkuota\b"),
    ("quota", r"\bquota\b"),
    ("pricing-page", r"/pricing\b"),
    ("subscription", r"\b(?:paid subscription|langganan berbayar)\b"),
)

# Exact literals that legitimately remain, keyed by path relative to the repo
# root. A match is ignored only when the allowed literal occurs in the same
# token, so adding one here cannot hide an unrelated string.
ALLOWED: dict[str, tuple[tuple[str, str], ...]] = {
    # Persisted handoff reason: inbox rows already store this value and the
    # dashboard renders it. Renaming needs a data migration + a web release.
    "src/channels/gate.py": (("ai_paused_quota", "persisted inbox handoff reason"),),
    "src/meta_runtime.py": (
        ("ai_paused_quota", "persisted inbox handoff reason"),
        ("credits_charged", "webhook response field consumed by web/lib/elevenagents-api.ts"),
    ),
    # Database table name from the baseline migration (no destructive migration
    # is shipped here) and its two deprecated configuration aliases.
    "src/control_plane/usage_limits.py": (
        ("credit_alerts", "baseline migration table name"),
        ("AI_CREDIT_QUOTA", "deprecated env alias read for one release"),
        ("AI_QUOTA_CYCLE_DAYS", "deprecated env alias read for one release"),
    ),
    # Response keys of the shipped dashboard (always null in the self-hosted
    # core, where tenants are not sold in tiers).
    "src/unified_server_inbox_routes.py": (
        ("plan_entitled", "dashboard response key"),
        ("plan_code", "dashboard response key"),
        ("plan_not_entitled", "dashboard reason key"),
    ),
    # Owner notification preference key stored in tenant settings.
    "src/unified_server_agent_routes.py": (("\"quota\"", "owner notification preference key"),),
    # Template gallery badge consumed by the shipped dashboard; removing it needs
    # a coordinated web release (web/lib/elevenagents-api.ts declares the field).
    "src/contracts/d24.py": (
        ("ai_paused_quota", "persisted inbox handoff reason"),
        ("recommended_plan", "dashboard template badge (web contract)"),
        ("recommended_plan: str", "dashboard template badge (web contract)"),
    ),
}


def _iter_source() -> list[Path]:
    return sorted(p for p in SRC.rglob("*.py") if "__pycache__" not in p.parts)


def _token_texts(path: Path) -> list[tuple[int, str]]:
    """(line, text) for every string/comment token in ``path``."""
    out: list[tuple[int, str]] = []
    with path.open("rb") as handle:
        try:
            tokens = tokenize.tokenize(handle.readline)
            for tok in tokens:
                if tok.type == tokenize.COMMENT:
                    out.append((tok.start[0], tok.string))
                elif tok.type == tokenize.STRING:
                    out.append((tok.start[0], tok.string))
        except (tokenize.TokenError, IndentationError, SyntaxError):
            # Untokenizable files are covered by ruff/pytest; nothing to scan.
            return out
    return out


def _violations(path: Path) -> list[str]:
    rel = path.relative_to(SRC.parent).as_posix()
    allowed = ALLOWED.get(rel, ())
    found: list[str] = []
    for line, text in _token_texts(path):
        cleaned = text
        for literal, _reason in allowed:
            cleaned = cleaned.replace(literal, "")
        for kind, pattern in BANNED:
            for match in re.finditer(pattern, cleaned, re.IGNORECASE):
                found.append(f"{rel}:{line}: [{kind}] {text.strip()[:140]}")
    return found


def test_no_commercial_saas_copy_under_src():
    violations: list[str] = []
    for path in _iter_source():
        violations.extend(_violations(path))
    assert not violations, (
        "commercial SaaS copy found under src/ — reword it in self-hosted terms "
        "or add the exact literal to ALLOWED with a reason:\n" + "\n".join(violations)
    )


def test_allowed_literals_still_exist():
    """Keep the allow-list honest: an unused entry must be deleted, not rot."""
    stale: list[str] = []
    for rel, entries in ALLOWED.items():
        path = SRC.parent / rel
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        for literal, _reason in entries:
            if literal not in text:
                stale.append(f"{rel}: {literal!r} is allow-listed but no longer present")
    assert not stale, "\n".join(stale)


@pytest.mark.parametrize(("kind", "pattern"), BANNED)
def test_pattern_shape(kind: str, pattern: str):
    """A malformed pattern would silently pass; it must compile."""
    assert re.compile(pattern, re.IGNORECASE), kind
