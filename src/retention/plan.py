from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import src.retention as _pkg  # late-bound: callers patch this name on the package

from .constants import DEFAULT_GUARD_S, FILE_CATEGORIES, MIN_GUARD_S, UUID_RE, _INBOX_AUTHORITY
from .errors import RetentionError
from .files import _file_identity, _file_reason, _preview_files
from .journal import _journal, _ledger_target, _open_journal, _validate_target
from .paths import _check_tenant, _store_for
from .rows import _apply_rows, _preview_rows, _ro


# ---------- plan --------------------------------------------------------------

def _plan_id(plan: dict) -> str:
    body = {k: v for k, v in plan.items() if k != "plan_id"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def preview(category: str, tenant: str, root: str | None = None, db: str | None = None,
            guard_s: int = DEFAULT_GUARD_S, max_items: int = 500, now: float | None = None,
            *, allow_absent_root: bool = False) -> dict:
    """Rencana penghapusan TANPA mengubah apa pun (SQLite dibuka read-only)."""
    _check_tenant(category, tenant)
    guard_s = max(MIN_GUARD_S, int(guard_s))
    now = time.time() if now is None else now
    store = _store_for(category, root, db, allow_absent_root=allow_absent_root)
    if allow_absent_root and not store.exists():
        targets, skipped = [], [{"id": str(store), "reason": "absent_root_verified"}]
    elif category in FILE_CATEGORIES:
        targets, skipped = _preview_files(store, category, now, guard_s, max_items)
    else:
        targets, skipped = _preview_rows(store, category, tenant, now, guard_s, max_items)
    by_reason: dict[str, int] = {}
    for s in skipped:
        by_reason[s["reason"]] = by_reason.get(s["reason"], 0) + 1
    plan = {
        "plan_version": 2, "policy_version": _pkg.POLICY_VERSION, "category": category,
        "tenant": tenant, "host": socket.gethostname(), "store": str(store),
        "created_at": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
        "guard_s": guard_s, "targets": targets, "skipped": skipped,
        "summary": {"eligible": len(targets), "skipped_by_reason": by_reason,
                    "bytes": sum(t["fp"][1] for t in targets) if category in FILE_CATEGORIES else None},
    }
    plan["plan_id"] = _plan_id(plan)
    return plan


# ---------- apply ---------------------------------------------------------------

def _validate_plan(plan: dict, category: str, tenant: str) -> Path:
    if plan.get("plan_id") != _plan_id(plan):
        raise RetentionError("plan_id tidak cocok (plan diubah)")
    if plan.get("policy_version") != _pkg.POLICY_VERSION:
        raise RetentionError(f"policy_version plan {plan.get('policy_version')!r} != {_pkg.POLICY_VERSION!r}")
    if plan.get("category") != category or plan.get("tenant") != tenant:
        raise RetentionError("kategori/tenant argumen tidak sama dengan plan")
    _check_tenant(category, tenant)
    if plan.get("host") != socket.gethostname():
        raise RetentionError("plan dibuat di host lain")
    store = Path(plan["store"])
    actual = _store_for(category, str(store) if category in FILE_CATEGORIES else None,
                        None if category in FILE_CATEGORIES else str(store))
    if actual != store:
        raise RetentionError("store plan tidak sama dengan store aktual")
    if plan.get("plan_version") != 2 or not isinstance(plan.get("targets"), list):
        raise RetentionError("plan_version/targets tidak valid; buat preview baru")
    for target in plan["targets"]:
        _validate_target(target, category, fingerprint=True)
    return store


def apply(plan: dict, category: str, tenant: str, max_items: int = 500, max_seconds: float = 60.0,
          journal: str | None = None, now: float | None = None, *,
          authoritative: bool = False, _inbox_authority=None) -> dict:
    """Terapkan plan: setiap target divalidasi ulang; perubahan keadaan = skip.

    authoritative=True HANYA via kwarg panggilan internal tervalidasi
    (policy_apply_canonical setelah revalidasi otoritas segar, atau
    policy_apply_tenant_records setelah guard jendela+eksklusi). Flag dalam
    body plan (hashable, buatan pemanggil) TIDAK PERNAH mengaktifkan mode
    authoritative di apply generik — pemalsuan plan tidak menaikkan hak.
    """
    store = _validate_plan(plan, category, tenant)
    if any(t["id"] == "inbox:tenant" for t in plan["targets"]) and _inbox_authority is not _INBOX_AUTHORITY:
        raise RetentionError("target inbox memerlukan otoritas penghapusan kanonis")
    guard_s = int(plan["guard_s"])
    deadline = time.monotonic() + max(0.0, max_seconds)
    res = {"deleted": [], "already_absent": [], "skipped": [], "errors": [], "remaining": 0}
    todo = list(plan["targets"])[: max(0, max_items)]
    res["remaining"] = len(plan["targets"]) - len(todo)
    if not journal:
        raise RetentionError("journal eksternal wajib sebelum penghapusan")
    fh = None
    try:
        fh = _open_journal(journal, store, category)
        # N01 handoff: the authority path is explicit, not a guessed empty dir.
        # EX sidecar remains held through quiescence, ledger and deletion.
        authority = os.environ.get('PRIVACY_JOURNAL_DIR', '').strip()
        if authority and UUID_RE.fullmatch(tenant):
            canonical = Path(authority) / f'{tenant}.jsonl'
            if Path(journal).absolute() == canonical.absolute():
                # D-24: migrasi VPS/container (lh_migration) dihapus; tidak ada
                # lagi migration hold yang bisa menahan journal privacy. Handoff
                # tetap eksplisit lewat PRIVACY_JOURNAL_DIR di atas.
                pass
        op_id = uuid.uuid4().hex
        _journal(plan, fh, "intent", op_id, targets=[_ledger_target(t) for t in todo])
    except OSError as e:
        if fh is not None:
            fh.close()
        res["errors"].append({"id": "journal", "error": type(e).__name__})
        res["remaining"] += len(todo)
        return res
    try:
        try:
            _apply_targets(store, category, tenant, todo, guard_s, deadline, res, now,
                           authoritative=authoritative)
        except (OSError, sqlite3.Error) as e:
            res["errors"].append({"id": "store", "error": type(e).__name__})
        _journal(plan, fh, "complete", op_id, **res)
    except OSError as e:
        # Intent sudah fsync sebelum mutasi; kegagalan completion tidak menghilangkan
        # identitas yang wajib diperiksa ulang saat restore.
        res["errors"].append({"id": "journal", "error": type(e).__name__})
    finally:
        fh.close()  # juga melepas flock
    return res


def _apply_targets(store: Path, category: str, tenant: str, todo: list[dict],
                   guard_s: int, deadline: float, res: dict, now: float | None,
                   *, authoritative: bool = False) -> None:
    if category in FILE_CATEGORIES:
        for i, t in enumerate(todo):
            if time.monotonic() > deadline:
                res["remaining"] += len(todo) - i
                break
            cur_now = time.time() if now is None else now
            reason, fp = _file_reason(store, t["id"], category, cur_now, guard_s)
            if reason == "already_absent":
                res["already_absent"].append(t["id"])
            elif reason:
                res["skipped"].append({"id": t["id"], "reason": reason})
            elif fp != t["fp"] or _file_identity(store, t["id"]) != t["identity"]:
                res["skipped"].append({"id": t["id"], "reason": "changed_since_plan"})
            else:
                try:
                    os.unlink(store / t["id"])
                    res["deleted"].append(t["id"])
                except OSError as e:
                    res["errors"].append({"id": t["id"], "error": type(e).__name__})
    else:
        # Hold the same process lock as Send/resolve across event + intent
        # deletion. A worker beyond its final guard cannot be revoked safely.
        from contextlib import ExitStack
        from src.storage.ticket_wa import dispatch_ownership
        inbox_targets = [t for t in todo if t["id"] == "inbox:tenant"]
        rows = [t for t in todo if t["id"] != "inbox:tenant"]
        if inbox_targets:
            if time.monotonic() >= deadline:
                res["remaining"] += len(inbox_targets)
            else:
                from src.inbox_state import delete_tenant_inbox
                with sqlite3.connect(str(store), timeout=5) as conn:
                    delete_tenant_inbox(conn, tenant)
                res["deleted"].append("inbox:tenant")
        ids = {int(t["id"].partition(":")[2]) for t in rows
               if t["id"].startswith("ticket_wa_intents:")}
        event_ids = [int(t["id"].partition(":")[2]) for t in rows
                     if t["id"].startswith("ticket_wa_intent_events:")]
        if event_ids:
            with _ro(store) as conn:
                for eid in event_ids:
                    row = conn.execute("SELECT intent_id FROM ticket_wa_intent_events WHERE id=?", (eid,)).fetchone()
                    if row:
                        ids.add(row[0])
        with ExitStack() as locks:
            for iid in sorted(ids):
                if not locks.enter_context(dispatch_ownership(iid, db_path=store)):
                    res["skipped"] += [{"id": t["id"], "reason": "dispatch_in_progress"} for t in rows]
                    return
            _apply_rows(store, category, tenant, rows, guard_s, deadline, res, now,
                        authoritative=authoritative)

