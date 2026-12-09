"""DATA-POLICY — metadata kebijakan publik default (candidate, bukan live).

Kontrak: runs/DATA-POLICY/shared-contract.json §policy_metadata.
GET /api/policy mengembalikan default ini apa adanya; status "candidate"
berarti versi tercatat untuk pelabelan UI, BUKAN janji berlaku. Aktivasi
("active" + effective_at) hanya lewat aktivasi runtime eksplisit yang
dilindungi (activate_policy di bawah, disimpan via state file
DATA_POLICY_STATE (0600), dibaca GET tanpa edit source) setelah gate
runtime/canary berikutnya diterima — TIDAK ADA endpoint mutasi publik.

Jam retensi (§retention_choices) dihitung murni dari timestamp tepercaya:
permintaan-hapus = store durable register_verified_request (operator/
admin-bound, idempoten, server timestamp), BUKAN string arbitrer —
verified_delete_due hanya memformat batas dari timestamp terdaftar.
Riwayat lama runs/DATA-PRIV yang menunda trigger/timestamp sebagai
OWNER_DECISION sudah SUPERSEDED oleh shared-contract; modul ini memakai
request store sebagai trigger.

Split layout (one responsibility per module, all re-exported unchanged below):

  core      versions, statuses, retention day constants, metadata validation
  clock     the retention clock and its fail-closed purge decisions
  requests  the durable verified deletion-request store and its guard
  state     the protected runtime activation state and readback

``src.policy_metadata`` is not a monkeypatch seam, so it is a real package
rather than an exec-loaded facade; every name that used to live on the single
module stays importable from this path.
"""
from __future__ import annotations

# Re-exported stdlib names: ``src.policy_metadata.X`` was importable before the split.
import hashlib  # noqa: F401
import json  # noqa: F401
import os  # noqa: F401
import re  # noqa: F401
import stat  # noqa: F401
import uuid  # noqa: F401
from datetime import datetime, timedelta, timezone  # noqa: F401
from pathlib import Path  # noqa: F401
from typing import Any  # noqa: F401

# One responsibility per module; every name below is re-exported unchanged.
from .clock import (  # noqa: F401
    _due,
    ledger_expiry_eligible,
    ledger_purge_decision,
    request_window,
    snapshot_retention_due,
    technical_log_due,
    verified_delete_due,
)
from .core import (  # noqa: F401
    CONSENT_VERSION,
    DELETION_LEDGER_MIN_DAYS,
    FULL_AUDIO_TRANSCRIPT_RETAINED,
    PRIVACY_VERSION,
    PURGE_EXCLUSIONS,
    SNAPSHOT_RETENTION_DAYS,
    STATUS_ACTIVE,
    STATUS_CANDIDATE,
    TECHNICAL_LOG_RETENTION_DAYS,
    TERMS_VERSION,
    TICKETS_POST_VERIFIED_DELETE_DAYS,
    PolicyError,
    _parse_ts,
    current_policy,
    demo_text_candidate,
    validate_policy,
)
from .requests import (  # noqa: F401
    REQUEST_SCHEMA,
    _ensure_request_table,
    _request_db,
    get_verified_request,
    register_verified_request,
    tenant_purge_eligible,
)
from .state import (  # noqa: F401
    STATE_ENV,
    STATE_VERSION,
    _atomic_write_json,
    _parent_chain_secure,
    _state_path,
    _valid_receipt,
    activate_policy,
    activate_policy_state,
    effective_policy,
)
