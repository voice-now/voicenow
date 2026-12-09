from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import src.retention as _pkg  # argparse builds --help from the package docstring

from .commands import (
    _canonical_register_cmd,
    _cmd_canonical_apply,
    _cmd_canonical_preview,
    _cmd_ledger_apply,
    _cmd_ledger_preview,
    _cmd_log_apply,
    _cmd_log_preview,
    _cmd_snapshot_apply,
    _cmd_snapshot_preview,
    _register_request_cmd,
)
from .constants import CATEGORIES, DEFAULT_GUARD_S
from .errors import RetentionError
from .plan import apply, preview
from .replay import journal_scopes, reapply

__doc__ = _pkg.__doc__

# ---------- CLI ------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.retention", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("preview", "apply"):
        sp = sub.add_parser(name)
        sp.add_argument("--tenant", required=True)
        sp.add_argument("--category", required=True, choices=CATEGORIES)
        sp.add_argument("--max-items", type=int, default=500)
    pv = sub.choices["preview"]
    pv.add_argument("--root")
    pv.add_argument("--db")
    pv.add_argument("--guard-s", type=int, default=DEFAULT_GUARD_S)
    pv.add_argument("--allow-absent-root", action="store_true",
                    help="verifikasi dan catat recordings absen (snapshot mengecualikan rekaman)")
    pv.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    ap_ = sub.choices["apply"]
    ap_.add_argument("--plan", required=True)
    ap_.add_argument("--max-seconds", type=float, default=60.0)
    # Wajib eksplisit: jurnal di dalam store yang di-backup ikut mundur saat restore
    # (tests/test_retention_restore.py) — lokasi ditentukan handoff-backup.md.
    ap_.add_argument("--journal", required=True)
    rp = sub.add_parser("reapply", help="setelah restore: terapkan ulang jurnal sebelum akses dibuka")
    rp.add_argument("--journal", required=True)
    rp.add_argument("--tenant", required=True)
    rp.add_argument("--category", required=True, choices=CATEGORIES)
    rp.add_argument("--root")
    rp.add_argument("--db")
    rp.add_argument("--source-store", help="path store asli dalam journal bila target restore berbeda")
    rp.add_argument("--allow-absent-root", action="store_true",
                    help="verifikasi dan catat recordings absen; ledger dan exact scope tetap wajib")
    rp.add_argument("--max-items", type=int, default=500)
    rp.add_argument("--max-seconds", type=float, default=60.0)
    scopes = sub.add_parser("scopes", help="daftar scope journal yang perlu replay, read-only")
    scopes.add_argument("--journal", required=True)
    pp = sub.add_parser("policy-preview", help="kanonis: preview purge tenant via otoritas kanonis (read-only, default operatif)")
    pp.add_argument("--tenant", required=True)
    pp.add_argument("--db")
    pp.add_argument("--guard-s", type=int, default=DEFAULT_GUARD_S)
    pp.add_argument("--max-items", type=int, default=500)
    pp.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    pp.set_defaults(func=_cmd_canonical_preview)
    pa = sub.add_parser("policy-apply", help="kanonis: apply plan policy-preview (revalidasi otoritas segar)")
    pa.add_argument("--tenant", required=True)
    pa.add_argument("--plan", required=True)
    pa.add_argument("--journal", required=True)
    pa.add_argument("--max-items", type=int, default=500)
    pa.add_argument("--max-seconds", type=float, default=60.0)
    pa.set_defaults(func=_cmd_canonical_apply)
    rr = sub.add_parser("register-request", help="kanonis: daftarkan verified deletion (operator, owner eksplisit, server timestamp)")
    rr.add_argument("--tenant", required=True)
    rr.add_argument("--owner-id", required=True)
    rr.add_argument("--db")
    rr.add_argument("--verified-by", required=True)
    rr.add_argument("--receipt", required=True)
    rr.set_defaults(func=_register_request_cmd)
    cp = sub.add_parser("canonical-register", help="RETENTION-04: register verified deletion via modul kanonis (CONTROL-04 provenance)")
    cp.add_argument("--tenant", required=True)
    cp.add_argument("--owner-id", required=True)
    cp.add_argument("--verified-by", required=True)
    cp.add_argument("--receipt", required=True)
    cp.set_defaults(func=_canonical_register_cmd)
    cx = sub.add_parser("canonical-preview", help="RETENTION-04: preview purge tenant via otoritas kanonis (read-only)")
    cx.add_argument("--tenant", required=True)
    cx.add_argument("--db")
    cx.add_argument("--guard-s", type=int, default=DEFAULT_GUARD_S)
    cx.add_argument("--max-items", type=int, default=500)
    cx.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    cx.set_defaults(func=_cmd_canonical_preview)
    ca = sub.add_parser("canonical-apply", help="RETENTION-04: apply plan canonical-preview (revalidasi otoritas segar)")
    ca.add_argument("--tenant", required=True)
    ca.add_argument("--plan", required=True)
    ca.add_argument("--journal", required=True)
    ca.add_argument("--max-items", type=int, default=500)
    ca.add_argument("--max-seconds", type=float, default=60.0)
    ca.set_defaults(func=_cmd_canonical_apply)
    lp = sub.add_parser("log-preview", help="DATA-POLICY DP-R1: inventaris + plan log teknis >--days (read-only)")
    lp.add_argument("--root", required=True)
    lp.add_argument("--days", type=float, default=14)
    lp.add_argument("--out", help="tulis plan JSON (identitas+fingerprint saja)")
    lp.set_defaults(func=_cmd_log_preview)
    la = sub.add_parser("log-apply", help="DATA-POLICY DP-R1: apply plan log-preview (guarded)")
    la.add_argument("--plan", required=True)
    la.add_argument("--root")
    la.add_argument("--max-items", type=int, default=500)
    la.set_defaults(func=_cmd_log_apply)
    gp = sub.add_parser("ledger-preview", help="DATA-POLICY DP-R1: keputusan purge ledger dari inventaris aktual (read-only)")
    gp.add_argument("--journal", required=True)
    gp.add_argument("--backup-dir", help="BACKUP_DIR manifest aktual untuk dependensi surviving backup")
    gp.set_defaults(func=_cmd_ledger_preview)
    ga = sub.add_parser("ledger-apply", help="DATA-POLICY DP03-R2: prune scope ledger eligible guarded (journal locking)")
    ga.add_argument("--journal", required=True)
    ga.add_argument("--backup-dir", help="BACKUP_DIR manifest aktual untuk dependensi surviving backup")
    ga.set_defaults(func=_cmd_ledger_apply)
    sp = sub.add_parser("snapshot-preview", help="DATA-POLICY DP03-R2: inventaris retensi snapshot 30 hari per-snapshot (read-only)")
    sp.add_argument("--days", type=float, default=30)
    sp.set_defaults(func=_cmd_snapshot_preview)
    sa = sub.add_parser("snapshot-apply", help="DATA-POLICY DP03-R2: apply snapshot purge guarded (fail-closed, tanpa hapus otomatis)")
    sa.add_argument("--days", type=float, default=30)
    sa.set_defaults(func=_cmd_snapshot_apply)
    a = ap.parse_args(argv)
    if hasattr(a, "func"):
        return a.func(a)
    try:
        if a.cmd == "reapply":
            runs = reapply(a.journal, a.category, a.tenant, root=a.root, db=a.db, source_store=a.source_store,
                           max_items=a.max_items, max_seconds=a.max_seconds, allow_absent_root=a.allow_absent_root)
            print(json.dumps([{k: (len(v) if isinstance(v, list) else v) for k, v in r.items()} for r in runs],
                             ensure_ascii=False))
            return 2 if any(r["errors"] or r["skipped"] or r["remaining"] for r in runs) else 0
        if a.cmd == "scopes":
            print(json.dumps(journal_scopes(a.journal), ensure_ascii=False))
            return 0
        if a.cmd == "preview":
            plan = preview(a.category, a.tenant, a.root, a.db, a.guard_s, a.max_items,
                           allow_absent_root=a.allow_absent_root)
            if a.out:
                Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
            print(json.dumps({k: plan[k] for k in ("plan_id", "category", "tenant", "host", "store", "summary")},
                             ensure_ascii=False))
            return 0
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        res = apply(plan, a.category, a.tenant, a.max_items, a.max_seconds, a.journal)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                       for k, v in res.items()}}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)}, ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, sqlite3.Error, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2

