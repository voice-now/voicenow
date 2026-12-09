from __future__ import annotations

import os
import stat
from pathlib import Path

from .constants import FILE_CATEGORIES, UUID_RE
from .errors import RetentionError


# ---------- identitas & store ------------------------------------------------

def _check_tenant(category: str, tenant: str) -> None:
    env_tid = (os.environ.get("TENANT_ID") or "").strip()
    if category in FILE_CATEGORIES:
        expected = env_tid or "host"
        if tenant != expected:
            raise RetentionError(f"tenant {tenant!r} != identitas proses {expected!r}")
    elif category == "demo-transcript":
        if tenant != "platform" or env_tid:
            raise RetentionError("demo-transcript hanya --tenant platform di host (tanpa TENANT_ID)")
    elif category == "tenant-records":
        if not UUID_RE.match(tenant):
            raise RetentionError("tenant-records butuh UUID tenant (bukan 'default'/slug)")
        if env_tid and env_tid != tenant:
            raise RetentionError(f"container tenant {env_tid!r} tidak boleh menghapus tenant lain")
    else:
        raise RetentionError(f"kategori tidak dikenal: {category!r}")


def _resolve_root(root: str | None, *, allow_absent_root: bool = False) -> Path:
    from src.metrics import RECORDINGS_DIR

    p = Path(root) if root else Path(RECORDINGS_DIR)
    # lstat does not hide EACCES as 'absent'. Every ancestor must exist and
    # be a real directory; only the final recordings entry may be missing.
    for component in reversed([p, *p.parents]):
        try:
            st = component.lstat()
        except FileNotFoundError:
            if component != p or not allow_absent_root or p.name != "recordings":
                raise RetentionError("root harus direktori 'recordings' yang ada")
            os.listdir(p.parent)  # permission/read errors must never become success
            resolved_parent = p.parent.resolve()
            real = resolved_parent / p.name
            if real.name != "recordings":
                raise RetentionError(f"root harus direktori 'recordings' yang ada: {real}")
            return real
        if stat.S_ISLNK(st.st_mode):
            raise RetentionError("root recordings dan parent tidak boleh symlink")
        if not stat.S_ISDIR(st.st_mode):
            raise RetentionError("root harus direktori 'recordings' yang ada")
    real = p.resolve()
    if real.name != "recordings":
        raise RetentionError(f"root harus direktori 'recordings' yang ada: {real}")
    os.listdir(real)  # also reject an unreadable existing root with zero targets
    return real


def _resolve_db(db: str | None) -> Path:
    from src import storage

    p = Path(db) if db else Path(storage.DB_PATH)
    if p.is_symlink() or not p.is_file() or p.suffix != ".db":
        raise RetentionError(f"db harus file .db biasa yang ada: {p}")
    return p.resolve()


def _store_for(category: str, root: str | None, db: str | None, *, allow_absent_root: bool = False) -> Path:
    if (root and category not in FILE_CATEGORIES) or (db and category in FILE_CATEGORIES):
        raise RetentionError("root/db tidak cocok dengan kategori")
    if allow_absent_root and category not in FILE_CATEGORIES:
        raise RetentionError("allow-absent-root hanya untuk kategori recordings")
    return (_resolve_root(root, allow_absent_root=allow_absent_root)
            if category in FILE_CATEGORIES else _resolve_db(db))


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

