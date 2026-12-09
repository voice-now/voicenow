from __future__ import annotations

import json
import sys
from pathlib import Path

from .errors import RetentionError
from .ledger import _ledger_prune_scopes, preview_ledger_purge
from .logs import _log_fp, apply_technical_log_retention, preview_technical_log_retention
from .paths import _resolve_db
from .plan import _plan_id
from .policy import (
    _cp_adapter,
    _resolve_policy_active,
    policy_apply_canonical,
    policy_apply_tenant_records,
    policy_preview_canonical,
    policy_preview_tenant_records,
)


def _register_request_cmd(a) -> int:
    """DATA-POLICY DP03-R1 / RETENTION-04 SAFE-01: operator terproteksi
    mendaftarkan verified deletion via modul kanonis (kontrak
    data-runtime04-1: tenant + owner_id eksplisit + verified_by + receipt).

    Tanpa modul kanonis = HOLD bersih (rc 3). Tidak pernah menulis otoritas
    lokal SQLite-tenants dan tidak pernah memakai boolean bypass. Timestamp =
    jam server saat pencatatan (first-write-wins idempoten, di sisi kanonis).
    """
    return _canonical_register_cmd(a)


def _canonical_register_cmd(a) -> int:
    """RETENTION-04: register via modul kanonis (kontrak data-runtime04-1).

    Tanpa modul = HOLD bersih (rc 3). Tidak pernah menulis otoritas lokal.
    """
    cp = _cp_adapter()
    if cp is None:
        print(json.dumps({"status": "aborted", "error": "RetentionError",
                          "message": "modul kanonis src.control_plane.data_policy belum "
                                     "tersedia — HOLD (integrasi DATA-R04-INTEGRATE)"},
                         ensure_ascii=False))
        return 3
    try:
        rec = cp.register_verified_deletion(
            tenant=a.tenant, owner_id=a.owner_id,
            verified_by=a.verified_by, receipt=a.receipt)
        print(json.dumps({"status": "registered", **rec}, ensure_ascii=False))
        return 0
    except (PermissionError, ValueError, RuntimeError) as e:
        print(json.dumps({"status": "aborted", "error": type(e).__name__, "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_canonical_preview(a) -> int:
    from src import storage

    try:
        plan = policy_preview_canonical(
            tenant=a.tenant, db=(a.db if a.db else str(storage.DB_PATH)),
            guard_s=a.guard_s, max_items=a.max_items)
        if a.out:
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: plan[k] for k in ("plan_id", "category", "tenant", "host", "store", "summary")}
                         | {"canonical_authority": plan["canonical_authority"]}, ensure_ascii=False))
        return 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_canonical_apply(a) -> int:
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        res = policy_apply_canonical(
            plan, tenant=a.tenant,
            max_items=a.max_items, max_seconds=a.max_seconds, journal=a.journal)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                        for k, v in res.items() if k != "canonical_revalidated"},
                          "canonical_revalidated": res.get("canonical_revalidated")}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_policy_preview(a) -> int:
    from src import storage

    try:
        db = _resolve_db(a.db if a.db else str(storage.DB_PATH))
        active = _resolve_policy_active(tenant=a.tenant, db=db)
        plan = policy_preview_tenant_records(
            tenant=a.tenant, db=str(db), active=active,
            guard_s=a.guard_s, max_items=a.max_items)
        if a.out:
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({k: plan[k] for k in ("plan_id", "category", "tenant", "host", "store", "summary")}
                         | {"retention_policy": plan["retention_policy"]}, ensure_ascii=False))
        return 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_policy_apply(a) -> int:
    from src import storage

    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        db_arg = plan.get("store")
        db = _resolve_db(db_arg if isinstance(db_arg, str) else str(storage.DB_PATH))
        active = _resolve_policy_active(tenant=a.tenant, db=db)
        res = policy_apply_tenant_records(
            plan, tenant=a.tenant, active=active,
            max_items=a.max_items, max_seconds=a.max_seconds, journal=a.journal)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                        for k, v in res.items()}}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_log_preview(a) -> int:
    from src.policy_metadata import TECHNICAL_LOG_RETENTION_DAYS as _log_days

    try:
        try:
            days = float(a.days)
        except (TypeError, ValueError):
            raise RetentionError("days log bukan angka valid — HOLD")
        if days != float(_log_days):
            raise RetentionError(
                f"--days {a.days!r} != retensi kanonis {_log_days} — HOLD")
        inv = preview_technical_log_retention(root=a.root, days=a.days)
        for c in inv["candidates"]:
            c["fp"] = _log_fp(Path(inv["root"]) / c["id"],
                              (Path(inv["root"]) / c["id"]).lstat())
        plan = {"plan_version": 2, "category": "technical-log",
                "root": inv["root"], "days": inv["days"], "cutoff": inv["cutoff"],
                "candidates": inv["candidates"], "skipped": inv["skipped"]}
        plan["plan_id"] = _plan_id(plan)
        if a.out:
            Path(a.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"plan_id": plan["plan_id"], "root": plan["root"],
                          "eligible": len(plan["candidates"]),
                          "skipped": len(plan["skipped"])}, ensure_ascii=False))
        return 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3


def _cmd_log_apply(a) -> int:
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        res = apply_technical_log_retention(plan, root=a.root, max_items=a.max_items)
        print(json.dumps({"plan_id": plan["plan_id"], **{k: (len(v) if isinstance(v, list) else v)
                                                        for k, v in res.items()}}, ensure_ascii=False))
        return 2 if res["errors"] or res["skipped"] or res["remaining"] else 0
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_ledger_preview(a) -> int:
    try:
        inv = preview_ledger_purge(journal=a.journal, backup_dir=a.backup_dir)
        print(json.dumps(inv, ensure_ascii=False))
        holds = sum(1 for s in inv["scopes"] if not s.get("purge"))
        return 0 if not inv["scopes"] or holds == len(inv["scopes"]) else 1
    except RetentionError as e:
        print(json.dumps({"status": "aborted", "error": "RetentionError", "message": str(e)},
                         ensure_ascii=False))
        print(f"[retention] DIBATALKAN: {e}", file=sys.stderr)
        return 3
    except (OSError, UnicodeError, json.JSONDecodeError) as e:
        print(json.dumps({"status": "error", "error": type(e).__name__}), file=sys.stdout)
        return 2


def _cmd_snapshot_preview(a) -> int:
    """DATA-POLICY DP03-R2: preview snapshot purge 30 hari per-snapshot (read-only).

    Membaca manifest final via cmd_retention_check yang sama (tiap run snapshot
    dilaporkan terpisah dengan umur dari created_at manifest); EXPIRED =
    kandidat purge owner/OPS, HOLD/UNKNOWN = ditahan. TIDAK menghapus apa pun."""
    import deploy.vn_backup as _vb

    class _A:
        days = a.days

    rc = _vb.cmd_retention_check(_A())
    print(json.dumps({"cmd": "snapshot-preview", "days": a.days,
                      "rc": rc,
                      "note": "EXPIRED=kandidat purge owner/OPS; HOLD/UNKNOWN=ditahan; tanpa hapus"},
                     ensure_ascii=False))
    return rc


def _cmd_snapshot_apply(a) -> int:
    """DATA-POLICY DP03-R2/RETENTION-04: apply snapshot purge destruktif guarded.

    Mendelegasikan ke deploy.vn_backup.cmd_retention_apply: hanya unit
    EXPIRED terverifikasi (manifest final valid + fingerprint cocok) yang
    dihapus; HOLD apapun = abort penuh tanpa hapus. rc diteruskan apa adanya
    (0 = dihapus/idempoten-ok, 2 = HOLD/unknown, 1 = gagal).
    """
    import deploy.vn_backup as _vb

    class _A:
        days = a.days

    rc = _vb.cmd_retention_apply(_A())
    print(json.dumps({"cmd": "snapshot-apply", "days": a.days, "rc": rc,
                      "note": "EXPIRED terverifikasi dihapus; HOLD=ditahan tanpa hapus"},
                     ensure_ascii=False))
    return rc


def _cmd_ledger_apply(a) -> int:
    """DATA-POLICY DP03-R2/RETENTION-04: apply purge ledger destruktif guarded.

    Recompute eligibilitas segar di bawah exclusive lock via _ledger_prune_scopes
    (payload preview apapun dari pemanggil TIDAK dipercaya — preview ulang di
    dalam lock; new row scope apapun / backup baru = HOLD; hanya full-eligible
    snapshot yang di-prune). Server clock nyata; knob --now dihapus (pengujian
    deterministik memakai fixture timestamp lama).
    """
    return _ledger_prune_scopes(journal=a.journal, backup_dir=a.backup_dir)

