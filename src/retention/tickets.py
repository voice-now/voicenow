from __future__ import annotations

import contextlib
import os
import socket
import sqlite3
import uuid
from pathlib import Path

import src.retention as _pkg  # late-bound: callers patch this name on the package

from .errors import RetentionError
from .journal import _journal, _open_journal
from .paths import _check_tenant
from .plan import _plan_id


@contextlib.contextmanager
def ticket_deletion_intent(tenant: str, ticket_id: int, *, journal: str | None = None):
    """Authenticated staff delete: fsync privacy intent before touching local data.

    The API supplies the verified tenant. No implicit journal directory is
    allowed: operators must bind the same authority used by backup/restore.
    """
    from src import storage
    _check_tenant('tenant-records', tenant)
    if journal is None:
        root = os.environ.get('PRIVACY_JOURNAL_DIR', '').strip()
        if not root or not Path(root).is_absolute():
            raise RetentionError('ticket deletion journal unavailable')
        journal = str(Path(root) / f'{tenant}.jsonl')
    store = Path(storage.DB_PATH).resolve()
    with storage._conn() as c:
        row = c.execute('SELECT * FROM tickets WHERE id=? AND tenant_id=?', (ticket_id, tenant)).fetchone()
        if not row:
            yield False
            return
        call_hash, source_hash = storage._ticket_deletion_hashes(c, row)
        target = {'id': f'tickets:{ticket_id}', 'identity': {'key': ticket_id, 'born': row['created_at']},
                  'ticket_delete': {'call_hash': call_hash, 'source_hash': source_hash}}
    plan = {'policy_version': _pkg.POLICY_VERSION, 'category': 'tenant-records', 'tenant': tenant,
            'host': socket.gethostname(), 'store': str(store), 'targets': [target]}
    plan['plan_id'] = _plan_id(plan)
    with _open_journal(journal, store, 'tenant-records') as fh:
        if os.environ.get('PRIVACY_JOURNAL_DIR'):
            # D-24: lh_migration dihapus — journal privacy tidak lagi ditahan migrasi.
            pass
        op = uuid.uuid4().hex
        _journal(plan, fh, 'intent', op, targets=[target])
        yield True  # host may now obtain the same deletion from the tenant container
        result = {'deleted': [], 'already_absent': [], 'skipped': [], 'errors': [], 'remaining': 0}
        _replay_ticket_delete(store, tenant, target, result)
        if result['skipped'] or result['errors']:
            # Keep the durable intent so restore cannot silently undo a
            # deletion whose dispatch or storage result needs reconciliation.
            raise RetentionError('ticket deletion requires reconciliation')
        _journal(plan, fh, 'complete', op, deleted=[target['id']])


def delete_ticket_authorized(tenant: str, ticket_id: int, *, journal: str | None = None) -> bool:
    with ticket_deletion_intent(tenant, ticket_id, journal=journal) as found:
        return found


def _replay_ticket_delete(store: Path, tenant: str, target: dict, result: dict) -> None:
    """Replay only this recorded ticket identity, including its message drafts."""
    from src import storage
    proof, identity = target['ticket_delete'], target['identity']
    with sqlite3.connect(str(store), timeout=5) as c:
        c.row_factory = sqlite3.Row
        c.execute('BEGIN IMMEDIATE')
        c.execute(storage.TICKET_TOMBSTONES_SCHEMA)
        row = c.execute('SELECT * FROM tickets WHERE id=? AND tenant_id=?', (identity['key'], tenant)).fetchone()
        if row and (row['created_at'] != identity['born'] or storage._ticket_deletion_hashes(c, row)
                    != (proof['call_hash'], proof['source_hash'])):
            result['skipped'].append({'id': target['id'], 'reason': 'identity_mismatch'})
            return
        try:
            if row:
                storage._delete_ticket_locked(c, row['id'], db_path=store)
            c.execute('INSERT OR IGNORE INTO ticket_request_tombstones(tenant_id,call_hash,source_hash) VALUES (?,?,?)',
                       (tenant, proof['call_hash'], proof['source_hash']))
        except ValueError:
            c.rollback()
            result['skipped'].append({'id': target['id'], 'reason': 'dispatch_in_progress'})
            return
        result['deleted' if row else 'already_absent'].append(target['id'])

