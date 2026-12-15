"""Dedicated AI inbox consent evidence; consent does not enable a sender."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path

from src.control_plane import db


@dataclass(frozen=True)
class Notice:
    version: str
    text: str
    locale: str = 'en'


# Version changes whenever the text changes. One version carries one canonical
# text per supported locale; consent evidence records exactly the locale text
# the owner saw. Since AIH-INBOX-20261103 this notice is the inbox section of
# the combined WhatsApp-link consent (c1.5) — it no longer claims to be a
# separate later opt-in — and activation is additionally gated by the tenant
# access check enforced elsewhere.
_NOTICE_VERSION = 'ai-inbox-20261216-v3'
# v2 (9 Dec 2026, OSS de-commercialization): the v1 text tied AI Inbox to paid
# subscription tiers. The self-hosted core has no tiers: every live tenant owns
# its Human Inbox, so the version is raised and the owner must accept the new
# text (old acceptance never satisfies the new text).
# v3 (16 Dec 2026): removed the promise of a live voice-call service, which is
# not implemented in this build.
_CURRENT_NOTICES: dict[str, Notice] = {
    'id': Notice(
        _NOTICE_VERSION,
        'AI Inbox adalah bagian Voice Now yang membantu membalas chat pelanggan di nomor WhatsApp resmi yang Anda hubungkan melalui WhatsApp Business Platform. Dengan persetujuan ini Anda mengizinkan Voice Now membaca pesan pelanggan Anda, termasuk foto, audio, atau dokumen yang didukung, dan mengirim balasan teks otomatis yang disusun dari knowledge base bisnis yang Anda terbitkan, tanpa persetujuan staf untuk setiap balasan. AI menjawab dalam bahasa pelanggan; bila jawaban tidak tersedia atau tidak aman, percakapan diteruskan ke staf dan tiket dapat dibuat. Staf dapat mengambil alih percakapan kapan saja dan mengembalikannya ke AI. Pesan quick action tiket tetap harus ditinjau dan disetujui staf satu per satu sebelum dikirim. AI Inbox aktif selama tenant Anda berjalan; menonaktifkannya di Pengaturan akan menghentikan balasan otomatis. Isi dan riwayat yang diperlukan untuk inbox, tiket, dan audit dapat disimpan sesuai Kebijakan Privasi. Anda dapat mencabut izin AI Inbox kapan saja di Pengaturan bagian Inbox; pencabutan menghentikan balasan otomatis dan tidak memengaruhi layanan pesan WhatsApp.',
        'id',
    ),
    'en': Notice(
        _NOTICE_VERSION,
        'AI Inbox is the Voice Now feature that helps reply to customer chats on the official WhatsApp number you connected through the WhatsApp Business Platform. With this consent you allow Voice Now to read your customer messages, including supported photos, audio, or documents, and to send automatic text replies composed from your published business knowledge base, without staff approval for each reply. The AI answers in the language the customer used; when no safe answer is available the conversation is handed to your staff and a ticket may be created. Staff can take over the conversation at any time and hand it back to the AI. Ticket quick-action messages still require staff review and approval one by one before sending. AI Inbox is active for as long as your tenant is running; turning it off in Settings stops automatic replies. Content and history needed for the inbox, tickets, and audit may be stored per the Privacy Policy. You can revoke the AI Inbox permission at any time in Settings under Inbox; revocation stops automatic replies and does not affect WhatsApp messaging.',
        'en',
    ),
}
_LOCALES = ('id', 'en')


class ConsentUnavailable(Exception):
    """The notice, ownership, or durable evidence cannot be verified."""


class ConsentConflict(Exception):
    """The displayed notice or observed state is no longer current."""


def _uuid(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise ConsentUnavailable('invalid identity') from None


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _current_notice(locale: str = 'en') -> Notice:
    notice = _CURRENT_NOTICES.get(locale)
    if (notice is None or not re.fullmatch(r'[A-Za-z0-9._-]{1,120}', notice.version)
            or not 1 <= len(notice.text) <= 20000):
        raise ConsentUnavailable('notice unavailable')
    return notice


def _notice_texts_clause() -> str:
    """SQL fragment matching the canonical text of any supported locale.

    Text equality is the binding condition; the stored sha256 is audit
    metadata derived from the same text.
    """
    return 'IN (' + ', '.join(_literal(n.text) for n in _CURRENT_NOTICES.values()) + ')'


def _fixture_record_evidence(*, tenant_id: str, owner_id: str, version: str,
                    displayed_text: str, explicit_opt_in: bool) -> str:
    """Legacy fixture helper; never use for runtime writes (no revision CAS).

    Runtime routes must use compare_write; the DB trigger alone cannot fence
    an older consent request that arrives after a later action.
    """
    tenant, owner = _uuid(tenant_id), _uuid(owner_id)
    notice = _current_notice()
    if explicit_opt_in is not True or version != notice.version or displayed_text != notice.text:
        raise ConsentUnavailable('notice mismatch or opt-in missing')
    digest = hashlib.sha256(notice.text.encode('utf-8')).hexdigest()
    sql = ('WITH inserted AS (INSERT INTO public.ai_inbox_consent_evidence '
           '(tenant_id,owner_id,notice_version,notice_text,notice_sha256,explicit_opt_in) VALUES '
           f"('{tenant}'::uuid,'{owner}'::uuid,{_literal(notice.version)},"
           f"{_literal(notice.text)},'{digest}',true) RETURNING id) SELECT id::text FROM inserted")
    try:
        receipt = db.psql_service(sql).strip()
        return str(uuid.UUID(receipt))
    except Exception:
        raise ConsentUnavailable('evidence could not be persisted') from None


def current_evidence(*, tenant_id: str, owner_id: str) -> bool:
    """Return current evidence or fail explicitly if the store cannot be read."""
    try:
        tenant, owner = _uuid(tenant_id), _uuid(owner_id)
        notice = _current_notice()
        sql = ('SELECT EXISTS (SELECT 1 FROM public.ai_inbox_consent_evidence e '
               'JOIN public.tenants t ON t.id=e.tenant_id AND t.owner_id=e.owner_id '
               f"WHERE e.tenant_id='{tenant}'::uuid AND e.owner_id='{owner}'::uuid "
               f"AND e.notice_version={_literal(notice.version)} "
               f'AND e.notice_text {_notice_texts_clause()} '
               'AND e.explicit_opt_in IS TRUE '
               'AND e.event_sequence > COALESCE((SELECT MAX(r.event_sequence) '
               'FROM public.ai_inbox_consent_revocations r WHERE r.tenant_id=e.tenant_id '
               'AND r.owner_id=e.owner_id), 0))')
        result = db.psql_service(sql).strip().lower()
        # The psql transport renders booleans as ``t``/``f`` while the psycopg
        # transport used by this server renders ``True``/``False``. Both are
        # the same answer; accepting only one spelling made every chat fail
        # closed with ``consent_unverified`` even after a valid acceptance.
        if result in ('t', 'true'):
            return True
        if result in ('f', 'false'):
            return False
        raise ConsentUnavailable('unexpected evidence response')
    except Exception as exc:
        raise ConsentUnavailable('evidence unavailable') from exc


def has_current_evidence(*, tenant_id: str, owner_id: str) -> bool:
    """Fail closed on missing notice, wrong owner, bad DB response, or errors."""
    try:
        return current_evidence(tenant_id=tenant_id, owner_id=owner_id)
    except ConsentUnavailable:
        return False


# ---------- independent activation journal (outside any database restore) ------

_JOURNAL_RECEIPT = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def _journal_dir() -> Path:
    """The activation journal lives on the API host filesystem, deliberately
    outside the database a restore overwrites."""
    return Path(os.path.abspath(os.environ.get('VOICE_NOW_STATE_DIR', 'cache'))) / 'inbox-consent-journal'


def _journal_append(*, tenant_id: str, action: str, receipt: str) -> bool:
    """Append one consent event to the independent activation journal.

    The journal is the restore proof required by activation_allowed: a
    database restore that resurrects older evidence cannot match a later
    journaled event, so consent stays closed. A failed append never breaks
    the consent write itself — it only keeps activation closed.
    """
    try:
        directory = _journal_dir()
        directory.mkdir(parents=True, exist_ok=True)
        record = {'receipt': receipt, 'action': action,
                  'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
        with open(directory / f'{tenant_id}.jsonl', 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, sort_keys=True) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        return True
    except OSError:
        return False


def _journal_last(tenant_id: str) -> dict | None:
    """Last well-formed journaled consent event; None on any doubt."""
    try:
        path = _journal_dir() / f'{tenant_id}.jsonl'
        if path.is_symlink() or not path.is_file():
            return None
        last = None
        with open(path, encoding='utf-8') as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                if (isinstance(record, dict)
                        and record.get('action') in ('accept', 'revoke')
                        and isinstance(record.get('receipt'), str)
                        and _JOURNAL_RECEIPT.fullmatch(record['receipt'])):
                    last = record
        return last
    except (OSError, ValueError):
        return None


def current_evidence_receipt(*, tenant_id: str, owner_id: str) -> str | None:
    """Receipt of the highest-sequence current evidence, or None (fail-closed)."""
    try:
        tenant, owner = _uuid(tenant_id), _uuid(owner_id)
        notice = _current_notice()
        sql = ('SELECT e.id::text FROM public.ai_inbox_consent_evidence e '
               'JOIN public.tenants t ON t.id=e.tenant_id AND t.owner_id=e.owner_id '
               f"WHERE e.tenant_id='{tenant}'::uuid AND e.owner_id='{owner}'::uuid "
               f"AND e.notice_version={_literal(notice.version)} "
               f'AND e.notice_text {_notice_texts_clause()} '
               'AND e.explicit_opt_in IS TRUE '
               'AND e.event_sequence > COALESCE((SELECT MAX(r.event_sequence) '
               'FROM public.ai_inbox_consent_revocations r WHERE r.tenant_id=e.tenant_id '
               'AND r.owner_id=e.owner_id), 0) '
               'ORDER BY e.event_sequence DESC LIMIT 1')
        result = db.psql_service(sql).strip()
        if not result:
            return None
        return str(uuid.UUID(result))
    except Exception:
        return None


def snapshot(*, tenant_id: str, owner_id: str) -> tuple[bool, str]:
    """Read consent and revision in one database snapshot, failing closed."""
    try:
        tenant, owner = _uuid(tenant_id), _uuid(owner_id)
        notice = _current_notice()
        sql = ("SELECT json_build_object('revision', greatest("
               f"coalesce((select max(event_sequence) from public.ai_inbox_consent_evidence where tenant_id='{tenant}'::uuid),0),"
               f"coalesce((select max(event_sequence) from public.ai_inbox_consent_revocations where tenant_id='{tenant}'::uuid),0))::text,"
               "'accepted', EXISTS (SELECT 1 FROM public.ai_inbox_consent_evidence e "
               'JOIN public.tenants t ON t.id=e.tenant_id AND t.owner_id=e.owner_id '
               f"WHERE e.tenant_id='{tenant}'::uuid AND e.owner_id='{owner}'::uuid "
               f"AND e.notice_version={_literal(notice.version)} "
               f'AND e.notice_text {_notice_texts_clause()} '
               'AND e.explicit_opt_in IS TRUE '
               'AND e.event_sequence > COALESCE((SELECT MAX(r.event_sequence) '
               'FROM public.ai_inbox_consent_revocations r WHERE r.tenant_id=e.tenant_id '
               'AND r.owner_id=e.owner_id), 0)))::text')
        result = json.loads(db.psql_service(sql).strip())
        if (not isinstance(result, dict) or not isinstance(result.get('accepted'), bool)
                or not isinstance(result.get('revision'), str)
                or not re.fullmatch(r'0|[1-9][0-9]{0,18}', result['revision'])):
            raise ConsentUnavailable('invalid snapshot')
        return result['accepted'], result['revision']
    except Exception as exc:
        raise ConsentUnavailable('evidence unavailable') from exc


def revocation_revision(*, tenant_id: str, owner_id: str) -> str:
    """Return only the tenant revision for its current owner, without a notice."""
    try:
        tenant, owner = _uuid(tenant_id), _uuid(owner_id)
        sql = ("SELECT greatest("
               f"coalesce((select max(event_sequence) from public.ai_inbox_consent_evidence where tenant_id='{tenant}'::uuid),0),"
               f"coalesce((select max(event_sequence) from public.ai_inbox_consent_revocations where tenant_id='{tenant}'::uuid),0))::text "
               f"FROM public.tenants WHERE id='{tenant}'::uuid AND owner_id='{owner}'::uuid")
        result = db.psql_service(sql).strip()
        if not re.fullmatch(r'0|[1-9][0-9]{0,18}', result):
            raise ConsentUnavailable('revision unavailable')
        return result
    except Exception as exc:
        raise ConsentUnavailable('revision unavailable') from exc


def compare_write(*, tenant_id: str, owner_id: str, expected_revision: str, action: str,
                  version: str = '', displayed_text: str = '', explicit_opt_in: bool = False,
                  locale: str = 'en') -> str:
    """Write only against the exact tenant revision the owner saw.

    An acceptance must quote the canonical notice text of the locale the owner
    actually read; a revocation stays possible without any notice.
    """
    tenant, owner = _uuid(tenant_id), _uuid(owner_id)
    if (not isinstance(expected_revision, str)
            or not re.fullmatch(r'0|[1-9][0-9]{0,18}', expected_revision)
            or int(expected_revision) > 9223372036854775807):
        raise ConsentUnavailable('invalid revision')
    if action not in ('accept', 'revoke'):
        raise ConsentUnavailable('invalid action')
    # Withdrawal must remain possible if the notice becomes unavailable.
    notice = _current_notice(locale) if action == 'accept' else Notice('', '')
    if action == 'accept' and (explicit_opt_in is not True or version != notice.version or displayed_text != notice.text):
        raise ConsentConflict('notice changed or opt-in missing')
    digest = hashlib.sha256(notice.text.encode('utf-8')).hexdigest()
    sql = ('SET TRANSACTION ISOLATION LEVEL READ COMMITTED; SELECT public.ai_inbox_consent_compare_write('
           f"'{tenant}'::uuid,'{owner}'::uuid,{expected_revision}::bigint,{_literal(action)},"
           f"{_literal(notice.version)},{_literal(notice.text)},'{digest}')")
    try:
        result = db.psql_service(sql).strip()
        if result == 'stale':
            raise ConsentConflict('consent changed')
        receipt = str(uuid.UUID(result))
        _journal_append(tenant_id=tenant, action=action, receipt=receipt)
        return receipt
    except ConsentConflict:
        raise
    except Exception:
        raise ConsentUnavailable('consent action could not be persisted') from None


def _fixture_revoke(*, tenant_id: str, owner_id: str) -> str:
    """Legacy fixture helper without revision CAS; use compare_write in runtime."""
    tenant, owner = _uuid(tenant_id), _uuid(owner_id)
    sql = ('WITH inserted AS (INSERT INTO public.ai_inbox_consent_revocations '
           f"(tenant_id,owner_id) VALUES ('{tenant}'::uuid,'{owner}'::uuid) "
           'RETURNING id) SELECT id::text FROM inserted')
    try:
        return str(uuid.UUID(db.psql_service(sql).strip()))
    except Exception:
        raise ConsentUnavailable('revocation could not be persisted') from None


def activation_allowed(*, tenant_id: str, owner_id: str) -> bool:
    """Fail closed, including after restoring a pre-revocation backup.

    A database snapshot can omit a later revocation and present old consent as
    current. Activation therefore requires two proofs on every call:

    1. Current consent evidence in the database (re-checked, never cached).
    2. The independent activation journal — host filesystem, outside any
       database restore path — whose latest event is exactly this acceptance.
       A restored database that resurrects older evidence cannot match a
       journaled later revoke, and evidence that predates the journal (or a
       lost/corrupt journal) stays closed.

    The dispatch side enforces the same authorization again immediately
    before every send (see src/inbox_uat.py dispatch fence), so a revocation
    that lands between ingress and dispatch still holds the message.
    """
    # Never cache consent: even while the remaining activation prerequisites
    # keep this gate closed, check the owner's latest evidence on each call.
    if not has_current_evidence(tenant_id=tenant_id, owner_id=owner_id):
        return False
    receipt = current_evidence_receipt(tenant_id=tenant_id, owner_id=owner_id)
    if receipt is None:
        return False
    last = _journal_last(tenant_id)
    return bool(last and last.get('action') == 'accept' and last.get('receipt') == receipt)
