"""Usage — runtime config, DB presence checks and the spool path.

Part of the :mod:`src.control_plane.usage` split; the facade re-exports every name here.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from src.control_plane import db

logger = logging.getLogger(__name__)


_psql = db.psql
_psql_service = db.psql_service  # compat for tests that patch <module>._psql


# ---------------------------------------------------------------------------
# config
# ---------------------------------------------------------------------------
SPOOL_PATH = Path(os.environ.get("USAGE_SPOOL_PATH", "cache/usage_spool.jsonl"))
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _is_db_unreachable(exc: Exception) -> bool:
    # NLC-B7: db.psql kini menyanitasi stderr → kenali dari kelasnya, bukan teks.
    if isinstance(exc, (db.DatabaseUnavailableError, db.DatabaseTimeoutError)):
        return True
    msg = str(exc).lower()
    # psql connection errors: could not connect, connection refused, no route to host, timeout
    needles = ["could not connect", "connection refused", "no route to host", "timeout", "could not translate host", "server closed the connection"]
    return any(n in msg for n in needles)
