"""Consented public demo text only; separate from telemetry and WhatsApp records.

Uses the existing runtime SQLite DB (VOICE_AGENT_DB). No browser write API.
All writes originate from server pipeline events. One bounded writer per call.
"""
from __future__ import annotations

import os
import fcntl
import hashlib
import json
from pathlib import Path
import re
import stat
from contextlib import contextmanager
import queue
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

NOTICE_VERSION = 'demo-text-20261022-v2'
LIFECYCLE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS demo_transcript_store (store_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS demo_transcript_consents (
 session_id TEXT PRIMARY KEY, consent_at TEXT NOT NULL, notice_json TEXT NOT NULL
);
'''
SCHEMA = '''
CREATE TABLE IF NOT EXISTS demo_transcript_sessions (
 session_id TEXT PRIMARY KEY REFERENCES demo_sessions(id), call_id TEXT,
 notice_version TEXT NOT NULL, consent_at TEXT NOT NULL, expires_at TEXT NOT NULL,
 model TEXT NOT NULL, persona TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'recording',
 closed_at TEXT, failure_code TEXT
);
CREATE TABLE IF NOT EXISTS demo_transcript_turns (
 session_id TEXT NOT NULL REFERENCES demo_transcript_sessions(session_id),
 turn_id TEXT NOT NULL, speaker TEXT NOT NULL CHECK(speaker IN ('user','agent')),
 sequence INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 text TEXT NOT NULL, text_final INTEGER NOT NULL DEFAULT 0,
 playout_status TEXT NOT NULL DEFAULT 'unknown',
 PRIMARY KEY(session_id, turn_id, speaker)
);
CREATE INDEX IF NOT EXISTS demo_transcript_expiry ON demo_transcript_sessions(expires_at);
'''


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def retention_days() -> int:
    return max(1, min(365, int(os.environ.get('DEMO_TRANSCRIPT_RETENTION_DAYS', '30'))))


def notice() -> dict:
    """Exact candidate snapshot shown before consent; never activates policy."""
    from src.policy_metadata import demo_text_candidate
    value = {**demo_text_candidate(), 'notice_version': NOTICE_VERSION,
             'retention_days': retention_days(), 'text': {
                 'id': ('Kandidat untuk uji internal. Percakapan teks pengunjung dan agen disimpan untuk evaluasi kualitas '
                        f'selama {retention_days()} hari, hanya dapat dibaca dan diekspor admin Voice Now. Audio tidak direkam. '
                        'Salinan cadangan terenkripsi disimpan 30 hari sejak dibuat, sehingga salinan teks dapat bertahan '
                        'hingga 60 hari sejak sesi. Teks kedaluwarsa atau dihapus dibersihkan sebelum pemulihan dibuka. '
                        'Setuju dan mulai demo berarti mengizinkan penyimpanan teks ini.'),
                 'en': ('Candidate for internal testing. Visitor and agent conversation text is stored for quality evaluation '
                        f'for {retention_days()} days, readable and exportable only by Voice Now administrators. Audio is not recorded. '
                        'Encrypted backups are kept for 30 days from creation, so text copies may survive for up to 60 days '
                        'from the session. Expired or deleted text is removed before a restored service opens. '
                        'Agree and start demo means you consent to this text storage.'),
             }}
    value['snapshot_sha256'] = hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return value


def capture_enabled() -> bool:
    # Owner-attended internal canary only. No public activation is implied.
    return os.environ.get('DEMO_TRANSCRIPT_CANDIDATE_ENABLED') == '1' and retention_days() == 30


def _regular(path: Path, *, missing: bool = False) -> None:
    for item in (path, *path.absolute().parents):
        try:
            value = item.lstat()
        except FileNotFoundError:
            if missing:
                continue
            raise ValueError('demo text journal/store missing') from None
        if stat.S_ISLNK(value.st_mode):
            raise ValueError('demo text symlink path rejected')
        if item == path and not stat.S_ISREG(value.st_mode):
            raise ValueError('demo text journal/store must be regular file')


def _journal_path(db: Path, journal: Path | str | None = None, *, store_root: Path | None = None) -> Path:
    raw = journal or os.environ.get('DEMO_TRANSCRIPT_DELETE_JOURNAL')
    if not raw:
        raise ValueError('demo text deletion journal required')
    if '..' in Path(raw).parts or '..' in db.parts or (store_root is not None and '..' in store_root.parts):
        raise ValueError('demo text parent traversal path rejected')
    dest = Path(raw).absolute()
    _regular(dest, missing=True)
    scope = Path(store_root).absolute() if store_root is not None else db.absolute().parent
    if not db.absolute().is_relative_to(scope):
        raise ValueError('demo text DB outside declared canonical scope')
    # Ledger must survive replacement of the complete data directory.
    if dest == db or dest.is_relative_to(scope):
        raise ValueError('demo text journal must be outside source/restore store')
    return dest


def _read_ledger(db: Path, journal: Path | str | None = None, *, restore_root: Path | None = None) -> list[dict]:
    _regular(db)
    dest = _journal_path(db, journal)
    _regular(dest)
    st = dest.stat()
    if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o600:
        raise ValueError('demo text journal requires owned 0600 file')
    parent = dest.parent.stat()
    if parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) & 0o077:
        raise ValueError('demo text journal requires owned private directory')
    with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as c:
        row = c.execute('SELECT store_id FROM demo_transcript_store').fetchone()
    try:
        records = [json.loads(line) for line in dest.read_text().splitlines()]
    except (ValueError, OSError) as exc:
        raise ValueError('demo text journal invalid') from exc
    header = records[0] if records and isinstance(records[0], dict) else {}
    if (not row or set(header) != {'format', 'store_id', 'source_root'}
            or header.get('format') != 'demo-text-deletions/2' or header.get('store_id') != row[0]
            or not isinstance(header.get('source_root'), str)):
        raise ValueError('demo text journal coverage/store identity unknown')
    source_root = Path(header['source_root'])
    if not source_root.is_absolute() or '..' in source_root.parts:
        raise ValueError('demo text canonical source scope unknown')
    if dest.is_relative_to(source_root):
        raise ValueError('demo text journal must be outside full canonical source scope')
    _journal_path(db, dest, store_root=restore_root if restore_root is not None else source_root)
    for record in records[1:]:
        if (not isinstance(record, dict) or set(record) != {'session_id', 'consent_at', 'deleted_at'}
                or not all(isinstance(v, str) and v for v in record.values())):
            raise ValueError('demo text journal entry invalid')
    return records


def initialize_ledger(*, db: Path, journal: Path, store_root: Path | None = None) -> None:
    """Explicit local/operator setup; no implicit recovery of a missing ledger."""
    db = Path(db).absolute()
    _regular(db)
    if store_root is None:
        raise ValueError('demo text full canonical backup scope required')
    scope = Path(store_root).absolute()
    dest = _journal_path(db, journal, store_root=scope)
    if dest.exists():
        records = _read_ledger(db, dest)
        if records[0]['source_root'] != str(scope):
            raise ValueError('demo text canonical backup scope changed; HOLD')
        return
    with sqlite3.connect(db) as c:
        c.executescript(LIFECYCLE_SCHEMA)
        row = c.execute('SELECT store_id FROM demo_transcript_store').fetchone()
        if row:
            raise ValueError('demo text journal missing for initialized store; recover original ledger')
        if (c.execute('SELECT COUNT(*) FROM demo_transcript_sessions').fetchone()[0]
                or c.execute('SELECT COUNT(*) FROM demo_transcript_turns').fetchone()[0]):
            raise ValueError('demo text journal legacy coverage unknown; do not adopt historical text')
        identity = str(uuid.uuid4())
        from src.policy_metadata import _atomic_write_json
        # Same protected, atomic 0600 writer used by policy activation state.
        _atomic_write_json(dest, {'format': 'demo-text-deletions/2', 'store_id': identity,
                                 'source_root': str(scope)})
        c.execute('INSERT INTO demo_transcript_store VALUES (?)', (identity,))


def _purge_database(db: Path, records: list[dict], *, preview: bool = False) -> int:
    stamp = datetime.now(timezone.utc)
    with sqlite3.connect(db) as c:
        c.execute('PRAGMA secure_delete=ON')
        targets = set()
        for sid, expiry in c.execute('SELECT session_id,expires_at FROM demo_transcript_sessions'):
            try:
                parsed = datetime.fromisoformat(expiry)
                if parsed.tzinfo is None:
                    raise ValueError('missing timezone')
            except (TypeError, ValueError) as exc:
                raise ValueError('demo text expiry unknown; restore HOLD') from exc
            if parsed <= stamp:
                targets.add(sid)
        for item in records[1:]:
            row = c.execute('SELECT consent_at FROM demo_transcript_sessions WHERE session_id=?',
                            (item['session_id'],)).fetchone()
            if row and row[0] != item['consent_at']:
                raise ValueError('demo text journal session identity mismatch')
            if row:
                targets.add(item['session_id'])
        if preview:
            return len(targets)
        for sid in targets:
            c.execute('DELETE FROM demo_transcript_turns WHERE session_id=?', (sid,))
            c.execute('DELETE FROM demo_transcript_sessions WHERE session_id=?', (sid,))
        c.execute('DELETE FROM demo_transcript_turns WHERE session_id NOT IN (SELECT session_id FROM demo_transcript_sessions)')
    return len(targets)


def restore_gate(root: Path, *, journal: Path | str | None = None,
                 sqlite_paths: list[str] | None = None) -> dict:
    """Canonical offline restore gate. Validate ALL scope before modifying any DB.

    A snapshot is insufficient deletion authority: a current external ledger is
    mandatory for any populated demo text store. Unknown legacy coverage HOLDs.
    """
    root = Path(root).absolute()
    if any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('demo text restore root symlink rejected')
    if sqlite_paths is not None and any(Path(p).is_absolute() or '..' in Path(p).parts for p in sqlite_paths):
        raise ValueError('demo text restore path escapes root')
    paths = ([root / rel for rel in sqlite_paths] if sqlite_paths is not None
             else list(root.glob('*.db')))
    selected = []
    for db in paths:
        if not db.absolute().is_relative_to(root):
            raise ValueError('demo text restore path escapes root')
        _regular(db)
        with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as c:
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'demo_transcript_sessions' not in tables:
                continue
            count = c.execute('SELECT COUNT(*) FROM demo_transcript_sessions').fetchone()[0]
            count += c.execute('SELECT COUNT(*) FROM demo_transcript_turns').fetchone()[0]
            initialized = ('demo_transcript_store' in tables and
                           c.execute('SELECT COUNT(*) FROM demo_transcript_store').fetchone()[0])
        if not count and not initialized:
            continue
        try:
            records = _read_ledger(db, journal, restore_root=root)
        except sqlite3.Error as exc:
            raise ValueError('demo text journal legacy coverage unknown') from exc
        selected.append((db, records))
    for db, records in selected:
        _purge_database(db, records, preview=True)
    return {'databases': len(selected), 'deleted_sessions': sum(
        _purge_database(db, records) for db, records in selected)}


def sanitize_snapshot(snapshot: Path, *, source_db: Path, store_root: Path) -> int:
    """Only mutate an isolated online-backup copy, before hashing/encryption.

    The canonical producer supplies its entire source scope, not DB.parent.
    Unknown legacy provenance or a ledger included in that scope is a HOLD.
    """
    _regular(snapshot)
    scope = Path(store_root).absolute()
    if snapshot.absolute().is_relative_to(scope):
        raise ValueError('demo text snapshot must be isolated outside the live source scope')
    records = _read_ledger(source_db)
    _journal_path(source_db, store_root=scope)
    if records[0]['source_root'] != str(scope):
        raise ValueError('demo text canonical snapshot scope differs from ledger binding')
    with sqlite3.connect(f'file:{snapshot}?mode=ro', uri=True) as c:
        row = c.execute('SELECT store_id FROM demo_transcript_store').fetchone()
    if not row or row[0] != records[0]['store_id']:
        raise ValueError('demo text snapshot identity unknown')
    return _purge_database(snapshot, records)


def delete(session_id: str, *, journal: Path | str | None = None) -> None:
    """Verified operator request only; durable tombstone BEFORE deleting text.

    No public mutation endpoint. Consent evidence and billing are never purged.
    Ledger has no automatic expiry: >=37 days AND all backup dependencies must
    be resolved before any future operator compaction can be considered.
    """
    from src import storage
    db = Path(storage.DB_PATH).absolute()
    records = _read_ledger(db, journal)
    with _connection() as c:
        row = c.execute('SELECT consent_at FROM demo_transcript_sessions WHERE session_id=?', (session_id,)).fetchone()
    if not row:
        return
    record = {'session_id': session_id, 'consent_at': row[0], 'deleted_at': now()}
    dest = _journal_path(db, journal)
    fd = os.open(dest, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW)
    with os.fdopen(fd, 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write('\n' + json.dumps(record, sort_keys=True))
        fh.flush()
        os.fsync(fh.fileno())
    _purge_database(db, records + [record])


@contextmanager
def _connection():
    from src import storage
    conn = sqlite3.connect(str(storage.DB_PATH), timeout=0.15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def begin(session_id: str, *, notice_version: str, model: str, persona: str,
          notice_snapshot: dict | None = None) -> None:
    if notice_version != NOTICE_VERSION:
        raise ValueError('current transcript consent required')
    snapshot = notice()
    if notice_snapshot is not None and notice_snapshot != snapshot:
        raise ValueError('demo notice changed; re-acknowledgement required')
    if notice_snapshot is not None:
        from src import storage
        _read_ledger(Path(storage.DB_PATH).absolute())
    with _connection() as c:
        if not c.execute('SELECT id FROM demo_sessions WHERE id=?', (session_id,)).fetchone():
            raise ValueError('unknown demo session')
        stamp = now()
        existing = c.execute('SELECT notice_json FROM demo_transcript_consents WHERE session_id=?', (session_id,)).fetchone()
        notice_json = json.dumps(snapshot, sort_keys=True)
        if existing:
            if existing[0] != notice_json:
                raise ValueError('demo consent immutable; new acknowledgement required')
            return
        c.execute('INSERT INTO demo_transcript_sessions(session_id,notice_version,consent_at,expires_at,model,persona) VALUES (?,?,?,?,?,?)',
                  (session_id, notice_version, stamp, (datetime.now(timezone.utc)+timedelta(days=retention_days())).isoformat(), model, persona))
        c.execute('INSERT INTO demo_transcript_consents VALUES (?,?,?)', (session_id, stamp, notice_json))
    from src import storage
    os.chmod(storage.DB_PATH, 0o600)


def read(session_id: str) -> dict:
    purge()  # Read/export cannot bypass expiry or current deletion replay.
    with _connection() as c:
        row = c.execute('SELECT * FROM demo_transcript_sessions WHERE session_id=?', (session_id,)).fetchone()
        if not row or row['expires_at'] <= now():
            return {'status': 'legacy_unavailable', 'turns': []}
        turns = [dict(t) for t in c.execute('SELECT * FROM demo_transcript_turns WHERE session_id=? ORDER BY sequence', (session_id,))]
        result = dict(row)
        # A crash cannot turn an unfinished recording into a complete history.
        if result['status'] == 'recording':
            parent = c.execute('SELECT status FROM demo_sessions WHERE id=?', (session_id,)).fetchone()
            if parent and parent['status'] != 'active':
                result['status'] = 'partial'
        return {**result, 'turns': turns}


def recover_interrupted() -> int:
    """Single API writer startup: mark unfinished prior-process text as partial.

    Never run this during live calls or on a shared multi-writer store.
    """
    with _connection() as c:
        rows = c.execute("SELECT session_id FROM demo_transcript_sessions WHERE closed_at IS NULL AND status='recording'").fetchall()
        c.executemany("UPDATE demo_transcript_sessions SET status='partial',closed_at=? WHERE session_id=?", [(now(), r[0]) for r in rows])
    return len(rows)


def purge() -> int:
    """Enforced on startup and before each consented offer; child rows first.

    Existing backup restore remains closed until this purge is applied. Backups
    containing this DB must expire with the transcript policy (see runbook).
    """
    from src import storage
    db = Path(storage.DB_PATH).absolute()
    copies = [p.name for p in db.parent.glob('pre_migrate_v*.db')
              if re.fullmatch(r'pre_migrate_v[0-9]+\.db', p.name)]
    # Old stores with no visitor text need no ledger; populated/initialized ones
    # HOLD if current deletion coverage cannot be proven.
    return restore_gate(db.parent, sqlite_paths=[db.name, *copies])['deleted_sessions']


def write_event(session_id: str, event: dict) -> None:
    kind, turn = event.get('type'), event.get('turn_id')
    with _connection() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM demo_transcript_sessions WHERE session_id=? AND expires_at>?',
                         (session_id, now())).fetchone():
            return  # queued/retried events must never revive expired/deleted text
        if kind in ('stt', 'agent') and turn and isinstance(event.get('text'), str):
            speaker = 'user' if kind == 'stt' else 'agent'
            final = not event.get('partial', False)
            # Transport safety ceiling, not a response-generation token limit.
            text = event['text'][:64000]
            anchor = event.get('before_response_turn_id') if speaker == 'user' else None
            existing = c.execute('SELECT sequence FROM demo_transcript_turns WHERE session_id=? AND turn_id=? AND speaker=?', (session_id,str(turn),speaker)).fetchone()
            if anchor and not existing:
                target = c.execute("SELECT sequence FROM demo_transcript_turns WHERE session_id=? AND turn_id=? AND speaker='agent'", (session_id,str(anchor))).fetchone()
                if target:
                    c.execute('UPDATE demo_transcript_turns SET sequence=sequence+1 WHERE session_id=? AND sequence>=?', (session_id,target[0]))
            else:
                target = None
            c.execute('''INSERT INTO demo_transcript_turns
             (session_id,turn_id,speaker,sequence,created_at,updated_at,text,text_final)
             VALUES (?,?,?,(SELECT COALESCE(MAX(sequence),0)+1 FROM demo_transcript_turns WHERE session_id=?),?,?,?,?)
             ON CONFLICT(session_id,turn_id,speaker) DO UPDATE SET
             text=CASE WHEN demo_transcript_turns.text_final=0 OR excluded.text_final=1 THEN excluded.text ELSE demo_transcript_turns.text END,
             text_final=MAX(demo_transcript_turns.text_final,excluded.text_final),updated_at=excluded.updated_at''',
             (session_id, str(turn)[:160], speaker, session_id, now(), now(), text, int(final)))
            if target and not existing:
                c.execute('UPDATE demo_transcript_turns SET sequence=? WHERE session_id=? AND turn_id=? AND speaker=?', (target[0],session_id,str(turn),speaker))
        elif (kind == 'playout' or (kind == 'diag' and event.get('kind') == 'speak_done')) and turn:
            # Server drain is a proxy, never proof of what a person heard.
            state = 'interrupted' if event.get('cancelled') or event.get('status') == 'interrupted' else 'server_drained'
            c.execute("INSERT INTO demo_transcript_turns(session_id,turn_id,speaker,sequence,created_at,updated_at,text,text_final,playout_status) VALUES (?,?,'agent',(SELECT COALESCE(MAX(sequence),0)+1 FROM demo_transcript_turns WHERE session_id=?),?,?,'',0,?) ON CONFLICT(session_id,turn_id,speaker) DO UPDATE SET playout_status=CASE WHEN demo_transcript_turns.playout_status='interrupted' THEN 'interrupted' ELSE excluded.playout_status END,updated_at=excluded.updated_at", (session_id,str(turn),session_id,now(),now(),state))
        elif kind == 'diag' and event.get('kind') in ('reconnect', 's2s_unavailable'):
            c.execute("UPDATE demo_transcript_sessions SET status='partial' WHERE session_id=?", (session_id,))


class TranscriptWriter:
    def __init__(self, session_id: str, call_id: str, on_failure=None):
        self.session_id = session_id
        self.failed = False
        self.closed = False
        self._on_failure = on_failure
        self._queue = queue.Queue(maxsize=256)
        with _connection() as c:
            row = c.execute("UPDATE demo_transcript_sessions SET call_id=? WHERE session_id=? AND status='recording'", (call_id, session_id))
            if row.rowcount != 1:
                raise ValueError('consented demo store not ready')
        self._thread = threading.Thread(target=self._run, name='demo-text-writer', daemon=True)
        self._thread.start()

    def submit(self, event: dict) -> None:
        if self.closed or self.failed:
            return
        if event.get('type') not in ('stt', 'agent', 'diag', 'playout'):
            return
        try:
            self._queue.put_nowait(dict(event))
        except queue.Full:
            self._fail()

    def _fail(self):
        if not self.failed:
            self.failed = True
            if self._on_failure:
                try:
                    self._on_failure()
                except Exception:
                    pass

    def _persist_failure(self):
        try:
            with _connection() as c:
                c.execute("UPDATE demo_transcript_sessions SET status='save_failed',failure_code='write_failed' WHERE session_id=?", (self.session_id,))
        except (OSError, sqlite3.Error):
            pass  # in-memory failed flag + UI callback are still authoritative

    def _run(self):
        while True:
            try:
                event = self._queue.get(timeout=0.05)
            except queue.Empty:
                if self.closed:
                    break
                continue
            try:
                for attempt in range(3):
                    try:
                        write_event(self.session_id, event)
                        break
                    except sqlite3.OperationalError:
                        if attempt == 2:
                            raise
                        time.sleep(0.02)
            except Exception:
                self._fail()  # content/errors never go to generic logs
            finally:
                self._queue.task_done()
            if self.failed:
                self._persist_failure()
        if self.failed:
            self._persist_failure()
        try:
            with _connection() as c:
                c.execute("UPDATE demo_transcript_sessions SET status=CASE WHEN status IN ('save_failed','partial') THEN status WHEN NOT EXISTS (SELECT 1 FROM demo_transcript_turns WHERE session_id=demo_transcript_sessions.session_id) OR EXISTS (SELECT 1 FROM demo_transcript_turns WHERE session_id=? AND (text_final=0 OR playout_status='interrupted')) THEN 'partial' ELSE 'complete' END,closed_at=? WHERE session_id=?", (self.session_id, now(), self.session_id))
        except Exception:
            self._fail()

    def close(self, timeout: float = 0.75) -> bool:
        self.closed = True
        self._thread.join(timeout=timeout)
        if self._thread.is_alive():
            self._fail()
        return not self.failed
