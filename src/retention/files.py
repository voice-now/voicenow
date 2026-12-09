from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .constants import FILE_CATEGORIES, TEXT_KEYS


# ---------- aturan per kategori ---------------------------------------------

def _file_fp(st: os.stat_result) -> list[int]:
    return [st.st_ino, st.st_size, st.st_mtime_ns]


def _has_text_keys(path: Path) -> bool | None:
    """True bila ada baris berkunci teks; None bila tak bisa diklasifikasi.
    Hanya nama kunci yang diperiksa — isi tidak pernah dikeluarkan."""
    try:
        for line in path.read_text(encoding="utf-8", errors="strict").splitlines():
            if line.strip() and TEXT_KEYS & set(json.loads(line)):
                return True
    except (ValueError, OSError, TypeError):
        return None
    return False


def _file_reason(store: Path, name: str, category: str, now: float, guard_s: int) -> tuple[str | None, list[int] | None]:
    """(alasan_skip, fingerprint). alasan None = eligible."""
    if not FILE_CATEGORIES[category].match(name):
        return "name_mismatch", None
    p = store / name
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return "already_absent", None
    if p.is_symlink():
        return "symlink", None
    if not p.is_file() or p.resolve().parent != store:
        return "not_regular_file", None
    if now - st.st_mtime < guard_s:
        return "active_or_recent", None
    if category == "call-transcript":
        has = _has_text_keys(p)
        if has is None:
            return "unparseable", None
        if not has:
            return "metrics_only", None
    return None, _file_fp(st)


def _preview_files(store: Path, category: str, now: float, guard_s: int, max_items: int):
    targets, skipped = [], []
    pat = FILE_CATEGORIES[category]
    for name in sorted(os.listdir(store)):
        if not pat.match(name):
            continue  # file lain (greeting, harness, dll.) bukan urusan kategori ini
        reason, fp = _file_reason(store, name, category, now, guard_s)
        if reason:
            skipped.append({"id": name, "reason": reason})
        elif len(targets) < max_items:
            targets.append({"id": name, "fp": fp, "identity": _file_identity(store, name)})
        else:
            skipped.append({"id": name, "reason": "batch_limit"})
    return targets, skipped


def _file_identity(store: Path, name: str) -> dict:
    digest = hashlib.sha256()
    with (store / name).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return {"key": name, "sha256": digest.hexdigest()}

