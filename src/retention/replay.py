from __future__ import annotations

import os
import time
from pathlib import Path

import src.retention as _pkg  # late-bound: callers patch this name on the package

from .constants import DEFAULT_GUARD_S, FILE_CATEGORIES, _INBOX_TABLES, _INBOX_TARGET
from .errors import RetentionError
from .files import _file_identity, _file_reason
from .journal import _open_journal, _read_ledger
from .paths import _check_tenant, _store_for
from .plan import _apply_targets
from .rows import _ro, _row_identity, _row_reason
from .tickets import _replay_ticket_delete


def journal_scopes(journal: str) -> list[dict]:
    with _open_journal(journal, None, "", writable=False) as fh:
        scopes = _read_ledger(fh.read())
    return [{"category": c, "tenant": t, "source_store": s, "targets": len(targets)}
            for (c, t, s), targets in scopes.items() if targets]


def reapply(journal: str, category: str, tenant: str, *, root: str | None = None, db: str | None = None,
            source_store: str | None = None, max_items: int = 500, max_seconds: float = 60.0,
            allow_absent_root: bool = False) -> list[dict]:
    """Replay hanya identitas terhapus/intent belum selesai dari SATU scope eksplisit.
    Source-store boleh dipetakan ke path restore baru; tidak pernah ditulis kembali.
    Semua ledger divalidasi sebelum mutasi. Tidak ada preview kategori-wide."""
    _check_tenant(category, tenant)
    if max_items < 1:
        raise RetentionError("max-items replay harus positif")
    store = _store_for(category, root, db, allow_absent_root=allow_absent_root)
    source = source_store or str(store)
    if not Path(source).is_absolute() or os.path.normpath(source) != source:
        raise RetentionError("source-store harus path absolut normal")
    if ((category in FILE_CATEGORIES and Path(source).name != "recordings")
        or (category not in FILE_CATEGORIES and Path(source).suffix != ".db")):
        raise RetentionError("source-store di luar kategori")
    with _open_journal(journal, store, category, writable=False) as fh:
        scopes = _read_ledger(fh.read())
        return _replay_scoped(scopes, category, tenant, store, source, max_items, max_seconds,
                              allow_absent_root=allow_absent_root)


def _replay_scoped(scopes: dict, category: str, tenant: str, store: Path, source: str,
                   max_items: int, max_seconds: float, *, allow_absent_root: bool = False) -> list[dict]:
    if (category, tenant, source) not in scopes:
        if any(c == category and t == tenant for c, t, _ in scopes):
            raise RetentionError("source-store tidak cocok dengan scope journal")
        raise RetentionError("scope category/tenant/source-store tidak ditemukan dalam journal")
    targets = scopes[(category, tenant, source)]
    deadline = time.monotonic() + max(0.0, max_seconds)
    result = {"category": category, "tenant": tenant, "store": str(store), "source_store": source,
              "scope_found": True, "deleted": [], "already_absent": [], "skipped": [], "errors": [], "remaining": 0}
    if allow_absent_root and not store.exists():
        result.update(status="absent_root_verified", absence_verified=True,
                      already_absent=[target["id"] for target in targets])
        return [result]
    if not targets:
        result["status"] = "no_recorded_deletions"
        return [result]
    # Validasi ulang hanya identitas asal; rowid/fp baru dari store hasil restore.
    for start in range(0, len(targets), max_items):
        if time.monotonic() >= deadline:
            result["remaining"] += len(targets) - start
            break
        selected = []
        batch = targets[start:start + max_items]
        if category in FILE_CATEGORIES:
            for target in batch:
                reason, fp = _file_reason(store, target["id"], category, time.time(), DEFAULT_GUARD_S)
                if reason == "already_absent":
                    result["already_absent"].append(target["id"])
                elif reason:
                    result["skipped"].append({"id": target["id"], "reason": reason})
                elif _file_identity(store, target["id"]) != target["identity"]:
                    result["skipped"].append({"id": target["id"], "reason": "identity_mismatch"})
                else:
                    selected.append({"id": target["id"], "fp": fp, "identity": target["identity"]})
        else:
            with _ro(store) as conn:
                for target in batch:
                    if target["id"] == "inbox:tenant":
                        existing = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                        present = existing & _INBOX_TABLES
                        if not present:
                            # D-24: store yang tidak pernah punya inbox WhatsApp Web
                            # (schema inbox SQLite dihapus; inbox kini stateless di
                            # Supabase dengan cascade per tenant) tidak punya baris
                            # untuk dihapus di sini — catat sebagai sudah-absent,
                            # bukan HOLD yang menggantung selamanya.
                            result["already_absent"].append("inbox:tenant")
                        elif present != _INBOX_TABLES:
                            # Sebagian tabel ada = cakupan tidak diketahui → tetap HOLD.
                            result["errors"].append({"id": "inbox:tenant", "error": "incomplete_inbox_schema"})
                        else:
                            selected.append(dict(_INBOX_TARGET))
                        continue
                    table = target["id"].partition(":")[0]
                    identity = target["identity"]
                    if 'ticket_delete' in target:
                        _replay_ticket_delete(store, tenant, target, result)
                        continue
                    if table == "calls":
                        match = conn.execute("SELECT rowid FROM calls WHERE tenant_id=? AND call_id=?",
                                             (tenant, identity["key"])).fetchone()
                        ids = [match[0]] if match else []
                    elif table == "call_followup_events":
                        matches = [r for r in _pkg._rows(conn, table, category, tenant)
                                   if _row_identity(table, r) == identity]
                        if len(matches) > 1:
                            result["skipped"].append({"id": target["id"], "reason": "ambiguous_identity"})
                            continue
                        if not matches:
                            # An older backup may contain the ticket which was
                            # manually deleted in the source. Do not discard its
                            # dedupe record or claim it was absent on replay.
                            linked = conn.execute(
                                "SELECT e.rowid, e.created_at, t.status, e.call_id || char(0) || e.event_id, "
                                "NULL, e.created_at FROM call_followup_events e JOIN tickets t "
                                "ON t.id=e.ticket_id AND t.tenant_id=e.tenant_id AND t.call_id=e.call_id "
                                "WHERE e.tenant_id=?", (tenant,)).fetchall()
                            if any(_row_identity(table, r) == identity for r in linked):
                                result["skipped"].append({"id": target["id"], "reason": "linked_ticket_requires_review"})
                                continue
                        ids = [matches[0][0]] if matches else []
                    else:
                        ids = [identity["key"]]
                    rows = _pkg._rows(conn, table, category, tenant, ids) if ids else []
                    row = rows[0] if rows else None
                    if row is None:
                        result["already_absent"].append(target["id"])
                    elif _row_identity(table, row) != identity:
                        result["skipped"].append({"id": target["id"], "reason": "identity_mismatch"})
                    elif (reason := _row_reason(table, row, time.time(), DEFAULT_GUARD_S)):
                        result["skipped"].append({"id": target["id"], "reason": reason})
                    else:
                        item = {"id": f"{table}:{row[0]}", "fp": [str(row[1]), str(row[2])],
                                "identity": identity}
                        if "followups_fp" in target:
                            item["followups_fp"] = target["followups_fp"]
                        selected.append(item)
        if selected:
            # Ledger asal sudah durable dan terkunci; replay tidak membuat scope
            # inspeksi baru atau menulis ulang bukti sumber. Tetap validasi target ulang.
            res = {"deleted": [], "already_absent": [], "skipped": [], "errors": [], "remaining": 0}
            _apply_targets(store, category, tenant, selected, DEFAULT_GUARD_S, deadline, res, None)
            for key in ("deleted", "already_absent", "skipped", "errors"):
                result[key] += res[key]
            result["remaining"] += res["remaining"]
    return [result]

