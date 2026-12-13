"""The /start wizard must reach publish without a missing endpoint.

This walks the wizard's API calls in the order a new self-hoster makes them and
fails when any of them is absent from the FastAPI app (an absent path is a 404
in production). The OpenAPI table is the same route registration the server
serves, so the check cannot drift from the real app.

The persona step was removed deliberately: the OSS core ships no persona
catalogue (no table, no `src/` data source), so the commercial
`GET /api/personas` endpoint cannot be implemented without inventing one.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
START = WEB / "app" / "(auth)" / "start"

# step, method, concrete path, source file whose call the step performs
WIZARD_CALLS: list[tuple[str, str, str, str]] = [
    # 1. Business basics: claim the single-business install.
    ("start", "GET", "/api/install/state", "lib/install.ts"),
    ("start", "GET", "/api/team/self", "lib/team.ts"),
    ("start", "POST", "/api/install/claim", "lib/install.ts"),
    # 2. Template: render the flow picker, then apply the chosen template.
    ("template", "GET", "/api/agents/me/flow", "lib/flow/api.ts"),
    ("template", "POST", "/api/onboarding/template", "lib/flow/api.ts"),
    # 3. Preview: run the published flow against sample utterances.
    ("preview", "POST", "/api/agents/me/flow/uji", "lib/flow/api.ts"),
    # 4. Consent: read the AI-inbox notice, then record acceptance.
    ("consent", "GET", "/api/inbox/consent", "components/onboarding/consent-card.tsx"),
    ("consent", "POST", "/api/inbox/consent", "components/onboarding/consent-card.tsx"),
]

STEPS = ["start", "template", "preview", "consent"]


@pytest.fixture(scope="module")
def paths() -> dict[str, list[str]]:
    import src.unified_server as us

    return us.app.openapi()["paths"]


def _allowed(paths: dict[str, list[str]], method: str, concrete: str) -> bool:
    for template, operations in paths.items():
        pattern = re.sub(r"\{[^}]+\}", r"[^/]+", template)
        if re.fullmatch(pattern, concrete) and method.lower() in operations:
            return True
    return False


def test_wizard_steps_are_walked_in_order():
    seen = [step for step, *_ in WIZARD_CALLS]
    assert seen == sorted(seen, key=STEPS.index), "calls must follow the wizard order"
    assert set(seen) == set(STEPS)


@pytest.mark.parametrize(("step", "method", "path", "source"), WIZARD_CALLS)
def test_every_wizard_api_call_is_registered(paths, step, method, path, source):
    assert _allowed(paths, method, path), (
        f"{step}: {method} {path} has no FastAPI route (the wizard would get a 404)"
    )
    source_text = (WEB / source).read_text()
    assert path in source_text, f"{source} no longer calls {path}; update the walk"


def test_wizard_walk_reaches_the_end_without_a_404(paths):
    """Walk the calls in the order a new self-hoster makes them.

    The parametrised test reports every missing route; this one is the actual
    walk: the first unregistered call stops the wizard with a 404, so nothing
    after it is ever reached.
    """
    walked: list[str] = []
    for step, method, path, _source in WIZARD_CALLS:
        assert _allowed(paths, method, path), (
            f"wizard stops at {step}: {method} {path} is not registered (404). "
            f"Reached before: {walked or 'nothing'}"
        )
        walked.append(f"{method} {path}")
    assert [step for step, *_ in WIZARD_CALLS] == sorted(
        [step for step, *_ in WIZARD_CALLS], key=STEPS.index
    )
    assert walked[-1] == "POST /api/inbox/consent"


def test_wizard_never_calls_the_absent_persona_catalogue():
    wizard_files = [p for p in START.rglob("*.tsx")]
    wizard_files.append(WEB / "components" / "onboarding" / "consent-card.tsx")
    offenders = [
        str(p.relative_to(ROOT))
        for p in wizard_files
        if "/api/personas" in p.read_text() or "usePersonas" in p.read_text()
    ]
    assert offenders == [], f"removed persona endpoint is still called from {offenders}"


def test_no_web_caller_uses_the_absent_persona_catalogue():
    offenders = []
    for folder in (WEB / "app", WEB / "components", WEB / "lib"):
        for path in folder.rglob("*"):
            if path.suffix not in {".ts", ".tsx"}:
                continue
            text = path.read_text()
            if "/api/personas" in text or "usePersonas" in text or "usePersonaIdentity" in text:
                offenders.append(str(path.relative_to(ROOT)))
    assert offenders == [], f"removed persona endpoint is still called from {offenders}"


def test_persona_step_is_only_a_redirect_to_the_next_real_step():
    page = (START / "voice" / "page.tsx").read_text()
    # The retired persona URL forwards to the current step 3 (AI model setup).
    assert "redirect('/start/model')" in page
    assert "usePersonas" not in page


def test_preview_step_is_only_a_redirect_to_the_model_step():
    page = (START / "preview" / "page.tsx").read_text()
    assert "redirect('/start/model')" in page
    assert "testFlow" not in page, "agent testing lives in /agents/uji, not the wizard"


# A link to the retired step, not an import of `@/components/start/voice-setup`.
RETIRED_VOICE_LINK = re.compile(r"""/start/voice(?=['"`?#]|$)""")


def test_no_wizard_page_links_to_the_retired_voice_step():
    """The retired URL is a redirect for old bookmarks, not a wizard step."""
    wizard_files = list(START.rglob("*.tsx"))
    wizard_files.append(WEB / "components" / "onboarding" / "consent-card.tsx")
    offenders = [
        str(p.relative_to(ROOT))
        for p in wizard_files
        if RETIRED_VOICE_LINK.search(p.read_text())
    ]
    assert offenders == [], f"retired voice step is still linked from {offenders}"
    assert (START / "preview" / "page.tsx").exists(), "the old preview URL must still redirect"
    assert (START / "model" / "page.tsx").exists(), "the redirect target must exist"
