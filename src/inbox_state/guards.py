"""Input guards and the live-inbox fence (dulu di :mod:`src.inbox_state`)."""

from __future__ import annotations

import os
import sqlite3


def _required(*values: str) -> None:
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError('nonempty tenant, conversation, message and content required')


def published_faq_evidence(tenant: str, question: str) -> str | None:
    """Retrieve an unambiguous exact FAQ from this tenant's live voice KB.

    This is evidence, not a decision that sending the answer is safe; no
    transport, contextual reasoning, or contradiction check is implied.
    """
    from src.prompts import knowledge

    if not tenant or tenant != os.environ.get('TENANT_ID', '').strip() or not isinstance(question, str) or not question.strip():
        return None
    try:
        data = knowledge.load_yaml(knowledge.default_path())  # bypass request-local draft
        if not isinstance(data['faq'], list) or any(not isinstance(item, dict) for item in data['faq']):
            return None
        items = [item for item in data['faq']
                 if isinstance(item.get('q'), str) and item['q'].strip().casefold() == question.strip().casefold()]
        if any(not isinstance(item.get('a'), str) or not item['a'].strip() for item in items):
            return None
        matches = [item['a'].strip() for item in items]
    except (OSError, ValueError, KeyError, TypeError, knowledge.yaml.YAMLError):
        return None
    return matches[0] if matches and len(set(matches)) == 1 else None


def _require_live_inbox(c: sqlite3.Connection, tenant: str) -> None:
    if c.execute('SELECT 1 FROM inbox_tenant_tombstones WHERE tenant_id=?', (tenant,)).fetchone():
        raise ValueError('tenant inbox deleted')
