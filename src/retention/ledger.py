from __future__ import annotations

import json
import os
import stat
import time
from datetime import datetime, timezone
from pathlib import Path

from .backup import _open_backup_op_lock_held, _scan_backup_dependency
from .errors import RetentionError
from .journal import _open_journal, _read_ledger
from .paths import _fsync_dir


def _decide_ledger_purge(*, content: str, journal: str,
                         backup_dir: str | None = None,
                         now: float | None = None) -> dict:
    """Inti keputusan purge ledger dari isi journal aktual (RETENTION-04).

    Dipakai preview (read-only) dan prune (di bawah exclusive lock): timestamp
    entri aktual + dependensi backup aktual hasil rescan. coverage/dependency
    tak diketahui = HOLD, bukan compact spekulatif.
    """
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    from src import policy_metadata as _pm

    try:
        operations = _read_ledger(content)
    except RetentionError as e:
        raise RetentionError(f"journal ledger malformed/unreadable — HOLD: {e}") from e
    entries: dict[tuple, list[str]] = {}
    for line in content.splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            raise RetentionError("journal ledger malformed/unreadable — HOLD")
        if not isinstance(e, dict):
            raise RetentionError("journal ledger malformed/unreadable — HOLD")
        scope = (e.get("category"), e.get("tenant"), e.get("store"))
        entries.setdefault(scope, []).append(str(e.get("ts", "")))
    stamp = time.time() if now is None else now
    base = _dt.fromtimestamp(stamp, _tz.utc)
    backup_known = _scan_backup_dependency(backup_dir) if backup_dir is not None else None
    per_scope = []
    for scope in sorted(operations):
        raw_stamps = entries.get(scope, [])
        stamps = sorted(t for t in raw_stamps if _pm._parse_ts(t) is not None)
        coverage_ok = bool(stamps) and len(stamps) == len(raw_stamps)
        decision = _pm.ledger_purge_decision(
            first_entry_iso=stamps[0] if stamps else None,
            latest_entry_iso=stamps[-1] if stamps else None,
            backup_dependency=backup_known,
            coverage_known=coverage_ok,
            now=base,
        )
        per_scope.append({"scope": {"category": scope[0], "tenant": scope[1],
                                    "source_store": scope[2]},
                          "recorded_targets": len(operations[scope]),
                          "first_entry": stamps[0] if stamps else None,
                          "latest_entry": stamps[-1] if stamps else None,
                          **decision})
    eligible = [s for s in per_scope if s.get("purge")]
    partial_hold = bool(eligible) and len(eligible) != len(per_scope)
    return {"journal": str(Path(journal).resolve()), "scopes": per_scope,
            "surviving_backup_dependency": backup_known,
            "mutated": False,
            "partial_hold": partial_hold,
            "note": "purge ledger butuh keputusan owner/OPS; preview ini read-only"}


def preview_ledger_purge(*, journal: str, backup_dir: str | None = None,
                         now: float | None = None) -> dict:
    """Preview purge ledger dari inventaris aktual (DP-R1/RETENTION-04).

    Keputusan per scope memakai ledger_purge_decision atas timestamp entri
    journal AKTUAL dan dependensi backup AKTUAL hasil rescan penuh
    (_scan_backup_dependency: manifest final valid = surviving dependency;
    kosong-terinspeksi-penuh = False; symlink/malformed/partial/tak-terbaca/
    dir-unit-tanpa-manifest = UNKNOWN → HOLD fail-closed, tak pernah
    false-empty). Bukan bool pemanggil. TIDAK menghapus apa pun.
    """
    with _open_journal(journal, None, "", writable=False) as fh:
        content = fh.read()
    return _decide_ledger_purge(content=content, journal=journal,
                                backup_dir=backup_dir, now=now)


def _ledger_prune_scopes(*, journal: str, backup_dir: str | None = None) -> int:
    """Tulis ulang journal tanpa baris scope eligible (RETENTION-04 race-safe).

    Seluruh keputusan direcompute SEGAR di bawah dua lock berurutan tetap:
    fd operasi backup (EX, dari SEBELUM keputusan awal sampai rename/finally)
    lalu sidecar journal exclusive di dalamnya. Kooperatif cmd_backup tak
    bisa membuat manifest setelah probe; unkooperatif terdeteksi rescan
    segar setelah tmp-fsync. Tulis atomic (tmp+rename+fsync). New row scope
    apapun / backup baru / invalid = HOLD tanpa tulis. Gagal tulis = journal
    lama utuh + replay terbaca. Lock dilepas TANPA unlink (inode persisten).
    """
    jp_unresolved = Path(journal)
    for q in (jp_unresolved, *jp_unresolved.parents):
        try:
            st = q.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(st.st_mode):
            print(json.dumps({"status": "aborted", "error": "RetentionError",
                              "message": "journal path symlink — HOLD"}, ensure_ascii=False))
            return 3
    jp = jp_unresolved.resolve()
    op_fd = None
    if backup_dir is not None:
        res = _open_backup_op_lock_held(backup_dir)
        op_fd = res[0]
        if op_fd is None:
            print(json.dumps({"status": "no_op",
                              "message": f"backup sedang berjalan ({res[1]}) — HOLD, journal lama utuh"},
                             ensure_ascii=False))
            return 0
    try:
        with _open_journal(str(jp), None, "", writable=True) as fh:
            content = fh.read()
            try:
                inv = _decide_ledger_purge(content=content, journal=str(jp),
                                           backup_dir=backup_dir)
            except RetentionError as e:
                print(json.dumps({"status": "aborted", "error": "RetentionError",
                                  "message": str(e)}, ensure_ascii=False))
                return 3
            eligible = [s for s in inv["scopes"] if s.get("purge")]
            held = [s for s in inv["scopes"] if not s.get("purge")]
            if not inv["scopes"] or not eligible:
                print(json.dumps({"status": "no_op", "eligible": len(eligible),
                                  "held": len(held),
                                  "message": "tidak ada scope ledger eligible — HOLD semua"},
                                 ensure_ascii=False))
                return 0
            if held:
                # RETENTION-04 race (a): unrelated-scope row landed after the
                # operator's preview — pruning the eligible subset now would
                # strand a partial journal. HOLD everything, keep all rows.
                print(json.dumps({"status": "no_op", "eligible": len(eligible),
                                  "held": len(held),
                                  "message": "scope lain HOLD — prune parsial ditolak, semua baris dipertahankan"},
                                 ensure_ascii=False))
                return 0
            targets = {(s["scope"]["category"], s["scope"]["tenant"],
                        s["scope"]["source_store"]) for s in eligible}
            scopes_seen: set = set()
            drop = 0
            for line in content.splitlines():
                if not line.strip():
                    continue
                e = json.loads(line)
                scope = (e.get("category"), e.get("tenant"), e.get("store"))
                scopes_seen.add(scope)
                if scope in targets:
                    drop += 1
            if scopes_seen != targets:
                raise RetentionError(
                    "scope berubah sejak evaluasi — HOLD, tak ada yang di-prune")
            if drop == 0:
                print(json.dumps({"status": "no_op",
                                  "message": "scope eligible tak ditemukan di journal"},
                                 ensure_ascii=False))
                return 0
            if backup_dir is not None:
                recheck = _scan_backup_dependency(backup_dir)
                if recheck != inv["surviving_backup_dependency"]:
                    print(json.dumps({"status": "no_op",
                                      "message": "dependensi backup berubah selama prune — HOLD, journal lama utuh"},
                                     ensure_ascii=False))
                    return 0
            keep_text = ""
            tombstone = {"journal_version": 2, "event": "complete",
                        "pruned_scopes": sorted(f"{c}/{t}/{s}" for (c, t, s) in targets),
                        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "note": "ledger prune tombstone (baris scope eligible usai 37d+tanpa-dependensi)"}
            new_text = keep_text + json.dumps(tombstone, ensure_ascii=False) + "\n"
            tmp = jp.parent / f".ledger-prune-{os.getpid()}.tmp"
            tfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            try:
                with os.fdopen(tfd, "w", encoding="utf-8") as tf:
                    tfd = None
                    tf.write(new_text)
                    tf.flush()
                    os.fsync(tf.fileno())
                if backup_dir is not None:
                    commit_check = _scan_backup_dependency(backup_dir)
                    if commit_check != inv["surviving_backup_dependency"]:
                        print(json.dumps({"status": "no_op",
                                          "message": "dependensi backup berubah di jendela commit — HOLD, journal lama utuh"},
                                         ensure_ascii=False))
                        return 0
                os.rename(tmp, jp)
                _fsync_dir(jp.parent)
            finally:
                if tfd is not None:
                    os.close(tfd)
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    except (OSError, RetentionError, ValueError) as e:
        print(json.dumps({"status": "aborted", "error": type(e).__name__, "message": str(e)},
                         ensure_ascii=False))
        return 3
    finally:
        if op_fd is not None:
            import deploy.vn_backup as _vb2

            _vb2._release_backup_op_lock(op_fd)
    print(json.dumps({"status": "pruned", "scopes": len(targets), "lines_dropped": drop}, ensure_ascii=False))
    return 0

