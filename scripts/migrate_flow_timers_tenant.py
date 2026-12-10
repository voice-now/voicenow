#!/usr/bin/env python3
"""Backfill ``flow_timers.tenant_id`` from the stored conversation record.

Run 2c4 made the timer key ``(tenant_id, conversation_id, node_id, reason)``.
:func:`src.flow.graph.timers.migrate_tenant_scope` adds the column with a
single ``ALTER TABLE`` and then fills it by asking, per conversation, which
tenant owns the thread in ``inbox_threads``. This CLI supplies that resolver
from the database the API already uses (``DATABASE_URL`` /
``SUPABASE_DB_*``, through ``src.control_plane.db.psql_service``).

A conversation is resolved only when **exactly one** tenant owns a thread with
that id. Two or more owners is the very collision run 2c4 exists for, so the
script reports it as ambiguous and leaves the row unscoped instead of picking
one. A conversation with no stored thread is reported as unknown. Nothing is
guessed and no row is deleted; ids and payloads are preserved by the rebuild.

The default is a dry run: it prints the report and changes nothing. ``--apply``
writes the backfill; the same command repeated is a no-op because
already-scoped rows are skipped. Nothing here touches a production database on
its own - point ``DATABASE_URL`` at the environment you intend to migrate.

Usage:
    python scripts/migrate_flow_timers_tenant.py --db data/flow_timers.sqlite
    python scripts/migrate_flow_timers_tenant.py --db data/flow_timers.sqlite --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.flow.graph import binding, timers  # noqa: E402


class AmbiguousTenant(ValueError):
    """More than one tenant owns a thread with this conversation id."""


def resolver_from_database(conversation_id: str) -> str | None:
    """The single owning tenant, ``None`` when unknown, raise when ambiguous."""
    tenants = binding.tenants_for_conversation(conversation_id)
    if not tenants:
        return None
    if len(tenants) > 1:
        raise AmbiguousTenant(
            f"{len(tenants)} tenants share this conversation id; refusing to guess"
        )
    return tenants[0]


def migrate(
    db: str,
    *,
    apply: bool,
    resolve: Any = None,
    report_path: str | None = None,
) -> dict[str, Any]:
    """Run the migration against one timer store and print the report."""
    path = Path(db)
    if not path.is_file():
        raise SystemExit(f"migrate_flow_timers_tenant: no timer store at {db}")
    conn = timers.connect(path)
    try:
        report = timers.migrate_tenant_scope(
            conn, resolve or resolver_from_database, dry_run=not apply
        )
    finally:
        conn.close()
    if report_path:
        out = Path(report_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db",
        default=str(Path(timers.DEFAULT_STORE_PATH)),
        help="SQLite timer store (default: %(default)s)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write the backfill; without it the command is a dry run",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="also write the JSON report to this path",
    )
    args = parser.parse_args(argv)
    report = migrate(args.db, apply=args.apply, report_path=args.report)
    # Unresolved rows are reported, never guessed; make them visible to a shell.
    return 0 if not report["unresolved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
