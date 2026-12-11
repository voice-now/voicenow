"""The publish gate's consent versions must equal what /api/policy reports.

`has_current_consent()` accepts a `public.consents` row only when its
doc/terms/privacy versions match `current_consent_versions()`. The dashboard
writes the versions returned by `GET /api/policy`, which comes from
`src.policy_metadata`. When the SQL and the Python constants drift, every
consent accepted in the UI stops satisfying the gate and publishing silently
fails with `409 consent_required`.
"""

from __future__ import annotations

import re
from pathlib import Path

from src import policy_metadata

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"

_DEF = re.compile(
    r"create or replace function public\.current_consent_versions\(\).*?as \$\$(.*?)\$\$;",
    re.IGNORECASE | re.DOTALL,
)
_QUOTED = re.compile(r"'([^']+)'::text as (doc|terms|privacy)_version")


def _latest_consent_versions_sql() -> dict[str, str]:
    """Versions pinned by the newest migration that redefines the function."""
    versions: dict[str, str] = {}
    for path in sorted(MIGRATIONS.glob("*.sql")):
        for block in _DEF.finditer(path.read_text(encoding="utf-8")):
            pairs = _QUOTED.findall(block.group(1))
            if pairs:
                versions = {kind: value for value, kind in pairs}
    assert versions, "no migration defines public.current_consent_versions()"
    return versions


def test_sql_consent_versions_match_policy_metadata():
    sql = _latest_consent_versions_sql()
    expected = {
        "doc": policy_metadata.CONSENT_VERSION,
        "terms": policy_metadata.TERMS_VERSION,
        "privacy": policy_metadata.PRIVACY_VERSION,
    }
    assert sql == expected, (
        f"migrations pin {sql} but src/policy_metadata ships {expected}; "
        "a consent accepted in the dashboard would not satisfy publish's "
        "consent gate"
    )
