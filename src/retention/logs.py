from __future__ import annotations

import hashlib
import os
import stat
import time
from pathlib import Path

from .errors import RetentionError
from .plan import _plan_id


def preview_technical_log_retention(*, root: str, days: int = 14,
                                    now: float | None = None) -> dict:
    """Inventaris log teknis *.log lebih tua dari `days` (default 14, DP-R2).

    Read-only: kembalikan kandidat (path, mtime ISO, bytes); tidak menghapus.
    Root harus direktori biasa (bukan symlink); traversal di luar root
    ditolak; file yang tak bisa di-stat dilewati dengan alasan (fail-open
    untuk inventaris, fail-closed untuk hapus — penghapusan via apply biasa
    tidak disediakan di sini)."""
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    base = Path(root)
    try:
        st = base.lstat()
    except FileNotFoundError:
        raise RetentionError("root log tidak ada")
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RetentionError("root log harus direktori biasa (bukan symlink)")
    real = base.resolve()
    stamp = time.time() if now is None else now
    cutoff = stamp - days * 86400
    candidates, skipped = [], []
    for name in sorted(os.listdir(real)):
        if not name.endswith(".log"):
            continue
        p = real / name
        try:
            lst = p.lstat()
        except OSError:
            skipped.append({"id": name, "reason": "stat_failed_hold"})
            continue
        if p.is_symlink() or not p.is_file() or p.resolve().parent != real:
            skipped.append({"id": name, "reason": "not_regular_file_hold"})
            continue
        if lst.st_mtime >= cutoff:
            skipped.append({"id": name, "reason": "within_retention"})
            continue
        candidates.append({
            "id": name,
            "mtime": _dt.fromtimestamp(lst.st_mtime, _tz.utc).isoformat(timespec="seconds"),
            "bytes": lst.st_size,
        })
    return {"root": str(real), "days": days,
            "cutoff": _dt.fromtimestamp(cutoff, _tz.utc).isoformat(timespec="seconds"),
            "candidates": candidates, "skipped": skipped,
            "mutated": False}


def _log_fp(path: Path, st: "os.stat_result") -> list:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return [st.st_mtime_ns, st.st_size, digest.hexdigest()]


def apply_technical_log_retention(plan: dict, *, root: str | None = None,
                                  max_items: int = 500,
                                  now: float | None = None) -> dict:
    """Apply aktual atas plan preview_technical_log_retention (DP-R1).

    Setiap kandidat divalidasi ulang (nama .log, file biasa bukan symlink
    dalam root, fingerprint mtime+size+sha256 sama, masih di luar jendela);
    berubah/hilang = skip, bukan hapus. `days` plan HARUS sama dengan retensi
    log teknis kanonis (14) — NaN/negatif/nol/bogus = ditolak sebelum mutasi
    (fail-closed; override pendek arbitrer dilarang, owner-locked 14 berlaku).
    Tanpa journal (log teknis bukan bagian scope replay journal).
    """
    from src.policy_metadata import TECHNICAL_LOG_RETENTION_DAYS as _log_days

    if plan.get("plan_version") != 2 or plan.get("category") != "technical-log":
        raise RetentionError("plan bukan dari preview_technical_log_retention")
    if plan.get("plan_id") != _plan_id(plan):
        raise RetentionError("plan_id tidak cocok (plan diubah)")
    try:
        plan_days = float(plan.get("days", _log_days))
    except (TypeError, ValueError):
        raise RetentionError("days plan log bukan angka valid — HOLD")
    if not (plan_days == float(_log_days)):
        raise RetentionError(
            f"days plan log {plan.get('days')!r} != retensi kanonis {_log_days} — HOLD")
    base = Path(root) if root is not None else Path(plan["root"])
    try:
        st = base.lstat()
    except FileNotFoundError:
        raise RetentionError("root log tidak ada")
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RetentionError("root log harus direktori biasa (bukan symlink)")
    real = base.resolve()
    if real != Path(plan["root"]).resolve():
        raise RetentionError("root plan tidak sama dengan root aktual")
    from src.policy_metadata import TECHNICAL_LOG_RETENTION_DAYS as _log_days

    days = plan.get("days", _log_days)
    stamp = time.time() if now is None else now
    cutoff = stamp - float(days) * 86400
    res: dict = {"deleted": [], "already_absent": [], "skipped": [], "errors": []}
    for target in list(plan.get("candidates", []))[: max(0, max_items)]:
        name = target.get("id", "")
        if not isinstance(name, str) or not name.endswith(".log") or "/" in name:
            res["skipped"].append({"id": name, "reason": "name_mismatch"})
            continue
        p = real / name
        try:
            lst = p.lstat()
        except FileNotFoundError:
            res["already_absent"].append(name)
            continue
        except OSError as e:
            res["errors"].append({"id": name, "error": type(e).__name__})
            continue
        if p.is_symlink() or not p.is_file() or p.resolve().parent != real:
            res["skipped"].append({"id": name, "reason": "not_regular_file_hold"})
            continue
        if lst.st_mtime >= cutoff:
            res["skipped"].append({"id": name, "reason": "within_retention"})
            continue
        try:
            fp = _log_fp(p, lst)
        except OSError as e:
            res["errors"].append({"id": name, "error": type(e).__name__})
            continue
        if fp != target.get("fp"):
            res["skipped"].append({"id": name, "reason": "changed_since_plan"})
            continue
        try:
            os.unlink(p)
            res["deleted"].append(name)
        except OSError as e:
            res["errors"].append({"id": name, "error": type(e).__name__})
    res["remaining"] = len(plan.get("candidates", [])) - len(res["deleted"]) - len(
        res["already_absent"]) - len(res["skipped"]) - len(res["errors"])
    return res

