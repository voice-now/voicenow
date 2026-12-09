from __future__ import annotations

import fcntl
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path

import src.retention as _pkg  # late-bound: callers patch this name on the package

from .constants import CATEGORIES, FILE_CATEGORIES, UUID_RE, _INBOX_TARGET
from .errors import RetentionError
from .paths import _fsync_dir
from .rows import _tables


def _ledger_target(target: dict) -> dict:
    result = {"id": target["id"], "identity": target["identity"]}
    if "followups_fp" in target:
        result["followups_fp"] = target["followups_fp"]
    return result


def _validate_target(target: dict, category: str, fingerprint: bool = False) -> None:
    if not isinstance(target, dict) or not isinstance(target.get("id"), str):
        raise RetentionError("identitas target tidak valid")
    name = target["id"]
    if 'ticket_delete' in target:
        proof = target['ticket_delete']
        if (category != 'tenant-records' or not name.startswith('tickets:')
                or not isinstance(proof, dict) or set(proof) != {'call_hash', 'source_hash'}
                or not all(isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) for v in proof.values())):
            raise RetentionError('invalid ticket deletion proof')
    if "followups_fp" in target:
        fp = target["followups_fp"]
        if (category != "tenant-records" or not name.startswith("tickets:")
                or not isinstance(fp, str) or not re.fullmatch(r"[0-9a-f]{64}", fp)):
            raise RetentionError("fingerprint followup tidak valid")
    if name == "inbox:tenant":
        if (category != "tenant-records" or target.get("identity") != _INBOX_TARGET["identity"]
                or (fingerprint and target.get("fp") != _INBOX_TARGET["fp"])):
            raise RetentionError("target inbox tidak valid")
        return
    if category in FILE_CATEGORIES:
        if not FILE_CATEGORIES[category].fullmatch(name):
            raise RetentionError("nama target di luar kategori")
        identity = target.get("identity")
        if (not isinstance(identity, dict) or set(identity) != {"key", "sha256"}
            or identity["key"] != name or not isinstance(identity["sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", identity["sha256"])):
            raise RetentionError("identitas file tidak valid")
    else:
        table, sep, rid = name.partition(":")
        identity = target.get("identity")
        if table not in _tables(category) or not sep or not rid.isdigit() or int(rid) < 1:
            raise RetentionError("tabel/id target tidak valid")
        if not isinstance(identity, dict) or set(identity) != {"key", "born"}:
            raise RetentionError("identitas row tidak valid")
        if not isinstance(identity["born"], str) or not identity["born"]:
            raise RetentionError("waktu pembuatan row tidak valid")
        key = identity["key"]
        if table == "call_followup_events":
            if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
                raise RetentionError("event identity tidak valid")
        elif table == "calls":
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", key):
                raise RetentionError("call_id tidak valid")
        elif type(key) is not int or key != int(rid):
            raise RetentionError("PK row tidak valid")
    if fingerprint:
        fp = target.get("fp")
        size = 3 if category in FILE_CATEGORIES else 2
        kind = int if category in FILE_CATEGORIES else str
        if not isinstance(fp, list) or len(fp) != size or any(type(v) is not kind for v in fp):
            raise RetentionError("fingerprint target tidak valid")


def _journal_lock_path(journal: Path) -> Path:
    """Sidecar lock stabil untuk SATU identitas journal (SAFE-01).

    flock pada inode journal TIDAK bertahan melintasi os.rename (prune
    mengganti inode): writer yang membuka path lama lalu menulis setelah
    rename kehilangan entri di inode ter-unlink. Sidecar ini (nama tetap,
    se-direktori dengan journal) dipegang SEMUA jalur append/prune/scopes/
    replay SEBELUM inode journal dibuka, dan identitas inode diverifikasi
    ulang setelah lock — overlap tulis-vs-rename menjadi serial: kontensi =
    HOLD/retry bersih, tak pernah hilang diam-diam. Satu file lock + flock,
    di dalam modul journal ini (bukan framework baru).
    """
    return journal.parent / f".{journal.name}.lock"


class _LockedJournal:
    """fh journal + sidecar lock yang dilepas saat close.

    lock_fd None = read-only atas journal yang belum pernah ditulis: tak ada
    sidecar untuk dipegang (dan tak boleh dibuat) — tak ada penulis/pruner
    untuk dikoordinasi.
    """

    def __init__(self, fh, lock_fd: int | None):
        self._fh = fh
        self._lock_fd = lock_fd

    def __getattr__(self, name):
        return getattr(self._fh, name)

    def close(self) -> None:
        try:
            self._fh.close()
        finally:
            if self._lock_fd is not None:
                try:
                    fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(self._lock_fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _check_journal_boundary(journal: Path, store: Path, category: str) -> None:
    boundary = store.resolve() if category in FILE_CATEGORIES else store.resolve().parent
    if journal == boundary or boundary in journal.parents:
        raise RetentionError("journal harus di luar store sumber dan target restore")


def _open_journal(journal: str, store: Path | None, category: str, *, writable: bool = True):
    p = Path(journal)
    # SAFE-01: guard rantai unresolved DULU (tanpa resolve sebelum guard);
    # resolve hanya setelah guard lolos, dan identitas diverifikasi ulang
    # setelah sidecar lock dipegang.
    if any(q.is_symlink() for q in (p, *p.parents)):
        raise RetentionError("journal harus di luar store dan bukan symlink")
    if writable:
        missing = []
        parent = p.parent
        while True:
            try:
                exists = parent.exists()
            except OSError:
                exists = False
            if exists:
                break
            missing.append(parent)
            parent = parent.parent
        p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        for directory in reversed(missing):
            _fsync_dir(directory.parent)
    lock_path = _journal_lock_path(p)
    if any(q.is_symlink() for q in (lock_path, *lock_path.parents)):
        raise RetentionError("journal lock path bukan rantai direktori biasa — HOLD")
    # CF02-READONLY: read-only NEVER creates the sidecar — `scopes`/ledger-preview
    # must not write to the filesystem. The sidecar is persistent (every
    # writer/pruner creates it before the first append/rename and never unlinks
    # it), so its absence means no writer/pruner has ever run here and there is
    # nothing to exclude; the journal-inode flock below still covers that inode.
    # When it does exist it is the SAME inode the writer holds, so the SH lock
    # still serialises reader vs append/prune.
    if writable:
        lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    else:
        try:
            lock_fd = os.open(lock_path, os.O_RDWR | os.O_NOFOLLOW)
        except FileNotFoundError:
            lock_fd = None
    try:
        if lock_fd is not None:
            lst = os.fstat(lock_fd)
            if not stat.S_ISREG(lst.st_mode) or lst.st_uid != os.geteuid() or lst.st_mode & 0o077:
                raise RetentionError("journal lock harus file biasa milik proses dengan mode 0600")
            try:
                fcntl.flock(lock_fd, (fcntl.LOCK_EX if writable else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError as e:
                raise RetentionError("journal sedang dipakai operasi lain — HOLD/retry") from e
        real = p.resolve()
    except Exception:
        if lock_fd is not None:
            os.close(lock_fd)
        raise
    if store is not None:
        try:
            _check_journal_boundary(real, store, category)
        except Exception:
            if lock_fd is not None:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                finally:
                    os.close(lock_fd)
            raise
    if writable:
        missing = []
        parent = real.parent
        while not parent.exists():
            missing.append(parent)
            parent = parent.parent
        # Direktori sudah dibuat pra-lock dari rantai unresolved; ulangi
        # hanya bila resolve mengubah ejaan (tanpa menelan OSError baru).
        if missing:
            real.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            for directory in reversed(missing):
                _fsync_dir(directory.parent)
    elif not real.exists():
        if lock_fd is not None:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
        raise RetentionError("journal tidak ada; restore tidak boleh dibuka tanpa bukti")
    flags = os.O_RDWR | os.O_APPEND | os.O_CREAT if writable else os.O_RDONLY
    fd = os.open(real, flags | os.O_NOFOLLOW, 0o600)
    release_lock = True
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise RetentionError("journal harus file biasa milik proses dengan mode 0600")
        # SAFE-01: verifikasi identitas aktual setelah lock — path yang
        # di-resolve sebelum/saat lock harus menunjuk inode yang dibuka
        # (mendeteksi replace antara resolve dan open).
        try:
            cur = p.lstat()
        except FileNotFoundError:
            cur = None
        if cur is None or (cur.st_dev, cur.st_ino) != (st.st_dev, st.st_ino):
            raise RetentionError("journal berubah antara lock dan open — HOLD/retry")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if lock_fd is None:
            # CF03-FIRSTUSE: sebuah writer/pruner PERTAMA yang konkuren bisa
            # membuat sidecar lalu me-rename journal SETELAH ENOENT kita tetapi
            # SEBELUM kita mengunci inode ini — kita lalu memegang inode BARU
            # sementara pruner masih memiliki inode lama + sidecar, sehingga
            # lock EX sidecar tak lagi menyerialkan kita. Validasi ulang di
            # bawah kunci inode: bila sidecar sudah muncul, HOLD/retry — bukan
            # read tak terlindungi. Tetap read-only: hanya membuka sidecar yang
            # SUDAH ada (tanpa O_CREAT, tanpa tulis).
            try:
                probe = os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW)
            except FileNotFoundError:
                probe = None
            if probe is not None:
                os.close(probe)
                raise RetentionError("journal sidecar muncul saat read-only — HOLD/retry")
        fh = os.fdopen(fd, "a+" if writable else "r", encoding="utf-8")
        fd = None
        try:
            fh.seek(0)
            scopes = _read_ledger(fh.read())  # invalid ledger rejected before mutation
            # A source ledger restored inside an old snapshot is not authoritative,
            # even when replay points to a different target. Also applies to scopes.
            for source_category, _, source_store in scopes:
                _check_journal_boundary(real, Path(source_store), source_category)
            fh.seek(0)
            if writable:
                _fsync_dir(real.parent)
            release_lock = False
            return _LockedJournal(fh, lock_fd)
        except Exception:
            fh.close()
            raise
    finally:
        if fd is not None:
            os.close(fd)
        if release_lock and lock_fd is not None:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(lock_fd)


def _journal_now_iso() -> str:
    """Server timestamp journal: UTC nyata (tak bergantung TZ proses/test)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _journal(plan: dict, fh, event: str, op_id: str, **result) -> None:
    entry = {"journal_version": 2, "event": event, "op_id": op_id,
             "ts": _journal_now_iso(), "plan_id": plan["plan_id"],
             "policy_version": plan["policy_version"], "category": plan["category"], "tenant": plan["tenant"],
             "host": plan["host"], "store": plan["store"], "logical_delete": True, **result}
    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    fh.flush()
    os.fsync(fh.fileno())


def _read_ledger(content: str) -> dict:
    """Validasi semua entri sebelum replay; completion kosong membatalkan intent."""
    operations: dict[str, dict] = {}
    try:
        for line in content.splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            if not isinstance(e, dict):
                raise RetentionError("entri journal bukan object")
            if e.get("journal_version") != 2:
                if e.get("deleted") == []:
                    continue
                if isinstance(e.get("pruned_scopes"), list):
                    continue
                raise RetentionError("journal legacy tanpa identitas stabil; perlu rekonsiliasi operator")
            if "pruned_scopes" in e:
                # RETENTION-04: tombstones are validated, never ignored. A valid
                # prune tombstone is journal_version 2 + event complete +
                # non-empty pruned_scopes list of "category/tenant/abs-store"
                # strings (store part is an absolute path, so split in 2).
                _tomb = e.get("pruned_scopes")
                if (e.get("journal_version") != 2 or e.get("event") != "complete"
                        or not isinstance(_tomb, list) or not _tomb):
                    raise RetentionError("entri tombstone prune tidak valid")
                for _s in _tomb:
                    _parts = _s.split("/", 2) if isinstance(_s, str) else []
                    if (len(_parts) != 3 or not _parts[0] or not _parts[1]
                            or not _parts[2].startswith("/")):
                        raise RetentionError("entri tombstone prune tidak valid")
                continue
            category, tenant, source = e["category"], e["tenant"], e["store"]
            if category not in CATEGORIES or not isinstance(tenant, str):
                raise RetentionError("scope journal tidak valid")
            if ((category == "demo-transcript" and tenant != "platform")
                or (category == "tenant-records" and not UUID_RE.fullmatch(tenant))
                or (category in FILE_CATEGORIES and tenant != "host" and not UUID_RE.fullmatch(tenant))):
                raise RetentionError("tenant journal tidak valid")
            if not isinstance(source, str) or not Path(source).is_absolute() or os.path.normpath(source) != source:
                raise RetentionError("source store journal tidak valid")
            if ((category in FILE_CATEGORIES and Path(source).name != "recordings")
                or (category not in FILE_CATEGORIES and Path(source).suffix != ".db")):
                raise RetentionError("source store di luar kategori")
            if e["policy_version"] != _pkg.POLICY_VERSION or not re.fullmatch(r"[a-f0-9]{64}", e["plan_id"]):
                raise RetentionError("versi/plan journal tidak valid")
            op_id = e["op_id"]
            if not isinstance(op_id, str) or not re.fullmatch(r"[a-f0-9]{32}", op_id):
                raise RetentionError("operation journal tidak valid")
            scope = (category, tenant, source)
            if e["event"] == "intent":
                if op_id in operations or not isinstance(e.get("targets"), list):
                    raise RetentionError("intent journal duplikat/tidak valid")
                for target in e["targets"]:
                    _validate_target(target, category)
                if len({t["id"] for t in e["targets"]}) != len(e["targets"]):
                    raise RetentionError("target intent duplikat")
                operations[op_id] = {"scope": scope, "targets": e["targets"], "complete": False}
            elif e["event"] == "complete":
                op = operations.get(op_id)
                deleted = e["deleted"]
                if (op is None or op["complete"] or op["scope"] != scope or not isinstance(deleted, list)
                    or any(not isinstance(n, str) for n in deleted)
                    or not set(deleted) <= {t["id"] for t in op["targets"]}):
                    raise RetentionError("completion journal tidak cocok dengan intent")
                op["targets"] = [t for t in op["targets"] if t["id"] in deleted]
                op["complete"] = True
            else:
                raise RetentionError("event journal tidak valid")
    except (KeyError, TypeError, ValueError) as e:
        raise RetentionError("journal terpotong atau struktur tidak valid") from e
    scopes: dict[tuple, list] = {}
    for op in operations.values():
        targets = scopes.setdefault(op["scope"], [])
        for target in op["targets"]:
            if target not in targets:
                targets.append(target)
    for _scope, _targets in scopes.items():
        _targets.sort(key=lambda t: json.dumps(t, sort_keys=True))
    return scopes

