from __future__ import annotations

import fcntl
import json
import os
import stat
from pathlib import Path


def _manifest_ts_valid(manifest: dict) -> bool:
    """Manifest snapshot valid = created_at/completed_at ISO parseable (UTC-aware)."""
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    for key in ("created_at", "completed_at"):
        raw = manifest.get(key)
        if isinstance(raw, str):
            try:
                parsed = _dt.fromisoformat(raw)
            except ValueError:
                continue
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=_tz.utc)
            return True
    return False


def _known_root_metadata_file(run: Path) -> bool:
    """True hanya untuk file metadata root yang faktual dipahami (SAFE-01).

    last-run.json = status operasional cmd_backup (bukan unit, bukan
    dependensi); bentuknya diverifikasi (dict dengan kunci 'units' list).
    .lock sidecar / file dot lain BUKAN metadata yang dipahami. Apapun yang
    lain = unknown (HOLD di pemanggil), bukan diabaikan diam-diam.
    """
    if run.name == "last-run.json":
        try:
            if run.is_symlink() or not run.is_file():
                return False
            m = json.loads(run.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(m, dict) and isinstance(m.get("units"), list)
    return False


def _known_backup_op_lock(run: Path) -> bool:
    """True hanya untuk lock operasi backup aktual BACKUP_DIR/.lock.

    File lock cmd_backup (nama tepat `.lock`, file biasa bukan symlink)
    adalah identitas koordinasi yang dikenal — kehadirannya bukan UNKNOWN
    dan bukan dependensi. Symlink/non-file `.lock` TIDAK dikenal (HOLD di
    pemanggil). Dotfile lain tetap UNKNOWN; tanpa blanket-ignore.
    """
    if run.name != ".lock":
        return False
    try:
        if run.is_symlink() or not run.is_file():
            return False
    except OSError:
        return False
    return True


def _scan_backup_dependency(backup_dir: str) -> bool | None:
    """Surviving-backup dependency dari inventaris aktual (RETENTION-04).

    True = minimal satu manifest final valid; False = root genuinely kosong
    (terinspeksi penuh, tanpa manifest/unit content); None = UNKNOWN
    fail-closed (symlink/malformed/partial/tak-terbaca/dir unit berisi tanpa
    manifest — tak pernah false-empty). File metadata root yang faktual
    dipahami (last-run.json bentuk valid) bukan unit dan bukan unknown;
    file stray lain di root = UNKNOWN. Dir unit kosong bukan dependensi.
    """
    bdir = Path(backup_dir)
    try:
        if bdir.is_symlink() or not bdir.is_dir():
            return None
        try:
            top = bdir.resolve()
        except OSError:
            return None
        if not top.is_dir():
            return None
        try:
            run_dirs = sorted(p for p in top.iterdir())
        except OSError:
            return None
        manifests = 0
        unknown = False
        for run in run_dirs:
            try:
                if run.is_symlink():
                    unknown = True
                    continue
                if not run.is_dir():
                    if _known_root_metadata_file(run):
                        continue
                    if _known_backup_op_lock(run):
                        continue  # lock operasi backup aktual: koordinasi, bukan dependensi
                    unknown = True
                    continue
            except OSError:
                unknown = True
                continue
            try:
                units = sorted(p for p in run.iterdir())
            except OSError:
                unknown = True
                continue
            for unit in units:
                try:
                    if unit.is_symlink() or not unit.is_dir():
                        unknown = True
                        continue
                except OSError:
                    unknown = True
                    continue
                if unit.name.endswith(".partial"):
                    unknown = True
                    continue
                try:
                    entries = list(unit.iterdir())
                except OSError:
                    unknown = True
                    continue
                if not entries:
                    continue
                mf = unit / "manifest.json"
                try:
                    if mf.is_symlink() or not mf.is_file():
                        unknown = True
                        continue
                    m = json.loads(mf.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    unknown = True
                    continue
                if (isinstance(m, dict) and m.get("unit")
                        and m.get("format") == "voice-now-backup/1"
                        and _manifest_ts_valid(m)):
                    manifests += 1
                else:
                    unknown = True
        if unknown:
            return None
        return manifests > 0
    except OSError:
        return None


def _open_backup_op_lock_held(backup_dir: str) -> tuple:
    """Buka + kunci operasi backup persisten dan TAHAN (RET-S03-STABLE-LOCK).

    Bukan probe: fd EX-locked yang sama dipegang dari SEBELUM keputusan
    dependensi awal sampai commit tmp-fsync/rescan/rename/finally. Absen =
    dibuat 0600 eksklusif vs cmd_backup (path hilang BUKAN berarti tanpa
    writer). Urutan lock tetap: backup-op fd DULU, lalu sidecar journal di
    dalam — supaya aktor kooperatif tak pernah deadlock. Symlink/asing/HOLD
    = (None, pesan) tanpa keputusan optimistis.
    """
    import deploy.vn_backup as _vb

    return _vb._acquire_backup_op_lock(Path(backup_dir))


def _backup_op_lock_held(backup_dir: str) -> bool:
    """True bila lock operasi backup aktual sedang dipegang penulis (RET-S02).

    Probe non-blocking pada BACKUP_DIR/.lock yang ADA; gagal-kunci =
    backup berjalan = HOLD. Tak pernah membuat lock di sini. Absen =
    False (tak ada penulis untuk dikoordinasi); symlink/tak-terbaca/
    asing/unsafe = True (HOLD, bukan no-lock). Guard minimal eksisting:
    file biasa + uid milik proses + tanpa write group/other.
    """
    lock = Path(backup_dir) / ".lock"
    try:
        if lock.is_symlink():
            return True
        if not lock.is_file():
            return False
    except OSError:
        return True
    try:
        fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return True
    try:
        try:
            st = os.fstat(fd)
        except OSError:
            return True
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or st.st_mode & 0o022):
            return True
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)

