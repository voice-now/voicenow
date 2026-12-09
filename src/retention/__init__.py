"""DATA-PRIV DATA-03 — pembersihan data terkontrol (default PREVIEW).

    python -m src.retention preview --tenant T --category C [--root DIR | --db FILE] [--out plan.json]
    python -m src.retention apply   --tenant T --category C --plan plan.json --journal FILE
    python -m src.retention scopes --journal FILE    # inventaris scope, read-only
    python -m src.retention reapply --journal FILE --tenant T --category C [--db FILE | --root DIR]

Kebijakan: runs/DATA-PRIV/policy-matrix.csv. Kategori eksplisit (tanpa "semua"):

  call-audio       <recordings>/<call_id>_{far,near}.wav           P-01: tidak boleh ada
  call-transcript  <recordings>/<call_id>_turns.jsonl berisi teks  P-02: tidak boleh ada
  demo-transcript  SQLite demo_events user_turn/agent_turn         P-10 (tenant=platform)
  tenant-records   SQLite calls/tickets/reservations/chat_events   P-20 permintaan hapus
                   untuk SATU tenant UUID; tiket aktif/panggilan aktif dilewati

Pengaman: identitas tenant dicocokkan dengan env proses (container: TENANT_ID;
host: "host"/"platform"), root hanya direktori bernama `recordings` (bukan
symlink), file hanya dari listdir non-rekursif dengan nama ketat, symlink/
file baru-ditulis dilewati, plan berisi fingerprint + plan_id hash dan
divalidasi ulang per target saat apply, batas item/waktu, jurnal hanya
identitas (tanpa isi). Hapus SQLite = logical delete dalam transaksi
(secure_delete best-effort) — BUKAN jaminan pemusnahan fisik di WAL,
salinan file, ekspor, atau backup. mtime HANYA dipakai sebagai guard
file-sedang-ditulis, bukan hitung mundur retensi.
"""

from __future__ import annotations

# Re-exported stdlib names: ``src.retention.X`` was importable before the split.
import argparse  # noqa: F401
import contextlib  # noqa: F401
import fcntl  # noqa: F401
import hashlib  # noqa: F401
import json  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import socket  # noqa: F401
import sqlite3  # noqa: F401
import stat  # noqa: F401
import sys  # noqa: F401
import time  # noqa: F401
import uuid  # noqa: F401
from datetime import datetime, timezone  # noqa: F401
from pathlib import Path  # noqa: F401

# One responsibility per module; every name below is re-exported unchanged.
from .backup import (  # noqa: F401
    _backup_op_lock_held,
    _known_backup_op_lock,
    _known_root_metadata_file,
    _manifest_ts_valid,
    _open_backup_op_lock_held,
    _scan_backup_dependency,
)
from .cli import main  # noqa: F401
from .commands import (  # noqa: F401
    _canonical_register_cmd,
    _cmd_canonical_apply,
    _cmd_canonical_preview,
    _cmd_ledger_apply,
    _cmd_ledger_preview,
    _cmd_log_apply,
    _cmd_log_preview,
    _cmd_policy_apply,
    _cmd_policy_preview,
    _cmd_snapshot_apply,
    _cmd_snapshot_preview,
    _register_request_cmd,
)
from .constants import (  # noqa: F401
    ACTIVE_TICKET,
    CANONICAL_CP_MODULE,
    CATEGORIES,
    DEFAULT_GUARD_S,
    DEMO_TEXT_EVENTS,
    FILE_CATEGORIES,
    MIN_GUARD_S,
    POLICY_VERSION,
    RETENTION_POLICY_VERSION,
    TENANT_TABLES,
    TEXT_KEYS,
    UUID_RE,
    _INBOX_AUTHORITY,
    _INBOX_TABLES,
    _INBOX_TARGET,
)
from .errors import RetentionError  # noqa: F401
from .files import (  # noqa: F401
    _file_fp,
    _file_identity,
    _file_reason,
    _has_text_keys,
    _preview_files,
)
from .journal import (  # noqa: F401
    _LockedJournal,
    _check_journal_boundary,
    _journal,
    _journal_lock_path,
    _journal_now_iso,
    _ledger_target,
    _open_journal,
    _read_ledger,
    _validate_target,
)
from .ledger import (  # noqa: F401
    _decide_ledger_purge,
    _ledger_prune_scopes,
    preview_ledger_purge,
)
from .logs import (  # noqa: F401
    _log_fp,
    apply_technical_log_retention,
    preview_technical_log_retention,
)
from .paths import (  # noqa: F401
    _check_tenant,
    _fsync_dir,
    _resolve_db,
    _resolve_root,
    _store_for,
)
from .plan import (  # noqa: F401
    _apply_targets,
    _plan_id,
    _validate_plan,
    apply,
    preview,
)
from .policy import (  # noqa: F401
    _canonical_account_status,
    _cp_adapter,
    _excluded_tables_untouched,
    _policy_tables_ok,
    _read_canonical_authority,
    _resolve_policy_active,
    _verified_window_ok,
    policy_apply_canonical,
    policy_apply_tenant_records,
    policy_preview_canonical,
    policy_preview_tenant_records,
)
from .replay import (  # noqa: F401
    _replay_scoped,
    journal_scopes,
    reapply,
)
from .rows import (  # noqa: F401
    _apply_rows,
    _preview_rows,
    _preview_rows_canonical,
    _ro,
    _row_identity,
    _row_reason,
    _row_rule,
    _rows,
    _tables,
    _ticket_followups_snapshot,
    _ts_recent,
    _ts_valid,
)
from .tickets import (  # noqa: F401
    _replay_ticket_delete,
    delete_ticket_authorized,
    ticket_deletion_intent,
)
