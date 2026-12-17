"""Policy metadata — the protected runtime activation state and readback.

Part of ``src/policy_metadata``; see ``src/policy_metadata/__init__.py``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.policy_metadata.core import (
    PRIVACY_VERSION,
    STATUS_ACTIVE,
    TERMS_VERSION,
    PolicyError,
    _parse_ts,
    current_policy,
)

# State aktivasi runtime: file JSON 0600 milik proses; default = tidak ada
# file (candidate/null). Di luar repo (data/ = runtime, tidak di-track);
# test memakai path sintetis via DATA_POLICY_STATE.
STATE_ENV = "DATA_POLICY_STATE"
STATE_VERSION = 1

# Compatibility window for state files written by v1.0.0/v1.0.1: their hashed
# body included the removed consent_version ("c1.6") key. Accept that released
# format long enough to validate and rewrite it in the current format (without
# consent_version), then drop this branch after the next compatibility release.
_LEGACY_CONSENT_VERSION = "c1.6"
_STATE_INTEGRITY_KEYS = (
    "state_version", "terms_version", "privacy_version", "status",
    "effective_at", "approved_by",
)
_LEGACY_STATE_INTEGRITY_KEYS = (
    "state_version", "terms_version", "privacy_version", "consent_version",
    "status", "effective_at", "approved_by",
)


def _state_integrity_hash(data: dict[str, Any], keys: tuple[str, ...]) -> str:
    body = {k: data[k] for k in keys}
    return hashlib.sha256(
        json.dumps(body, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


# ---------- DP-R3: protected runtime activation state -------------------------


def _state_path(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit)
    return Path(os.environ.get(STATE_ENV, "data/policy_state.json"))


def _parent_chain_secure(dest: Path) -> None:
    """Tolak bila dest/parent dir adalah symlink atau bukan direktori biasa.

    Ancestor jauh (milik root/OS, mis. /private/var) TIDAK dinilai —
    kepemilikan hanya ditegakkan pada dest (bila ada) + parent langsung
    yang kita buat/tulisi. Tidak mengubah apa pun (korban tidak disentuh);
    pemeriksa murni lstat.
    """
    for component in (dest, *dest.absolute().parents):
        try:
            st = component.lstat()
        except FileNotFoundError:
            continue  # _atomic_write_json membuat parent hilang yang aman
        if stat.S_ISLNK(st.st_mode):
            raise PolicyError(f"state path symlink ditolak: {component}")
        if component is not dest and not stat.S_ISDIR(st.st_mode):
            raise PolicyError(f"parent state bukan direktori: {component}")
        if component is dest and not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
            raise PolicyError(f"state dest bukan file biasa: {component}")


def _atomic_write_json(dest: Path, record: dict[str, Any]) -> None:
    """Tulis JSON atomik milik proses 0600; tolak symlink/kolisi/unsafe-parent.

    Tulis memakai O_CREAT|O_EXCL|O_NOFOLLOW + nama acak (tanpa follow
    symlink, tanpa timpa korban); fsync file + fsync parent dir; verifikasi
    uid/mode sebelum os.replace. Korban tidak pernah dimodifikasi.
    """
    _parent_chain_secure(dest)
    try:
        current = dest.lstat()
    except FileNotFoundError:
        current = None
    if current is not None and (
        stat.S_ISLNK(current.st_mode) or not stat.S_ISREG(current.st_mode)
    ):
        raise PolicyError("state dest symlink/bukan-file ditolak (korban tak disentuh)")
    if current is not None and (
        current.st_uid != os.geteuid() or stat.S_IMODE(current.st_mode) & 0o077
    ):
        raise PolicyError("state dest asing/mode-longgar ditolak (korban tak disentuh)")
    dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    try:
        pst = dest.parent.lstat()
    except OSError as e:
        raise PolicyError(f"parent state tak bisa diverifikasi: {e}") from e
    if (stat.S_ISLNK(pst.st_mode) or not stat.S_ISDIR(pst.st_mode)
            or pst.st_uid != os.geteuid() or stat.S_IMODE(pst.st_mode) & 0o077):
        raise PolicyError("parent langsung symlink/bukan-dir/asing/mode-longgar ditolak")
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True).encode("utf-8")
    fd: int | None = None
    tmp: Path | None = None
    for _ in range(8):
        tmp = dest.with_name(f"{dest.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:12]}")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            tmp = None
            continue
        except OSError as e:
            raise PolicyError(f"state sementara tak bisa dibuat aman: {e}") from e
        break
    if fd is None or tmp is None:
        raise PolicyError("kolisi nama state sementara berulang — HOLD")
    try:
        with os.fdopen(fd, "wb") as fh:
            fd = None
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        st = tmp.lstat()
        if (stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode)
                or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o077):
            raise PolicyError("state sementara bukan milik proses/0600")
        os.replace(tmp, dest)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        dirfd = os.open(dest.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def _valid_receipt(receipt: object) -> bool:
    return isinstance(receipt, str) and bool(receipt.strip()) and len(receipt.strip()) >= 8


def activate_policy_state(*, confirmed: bool, approved_by: str,
                           gate_receipt: str,
                           effective_at: str | None = None,
                           state_file: str | None = None,
                           now: datetime | None = None) -> dict[str, Any]:
    """Aktivasi runtime terproteksi dengan persistensi atomik + receipt hash.

    Syarat: confirmed=True, approved_by eksplisit, gate_receipt eksplisit
    (bukti gate runtime/canary berikutnya — bool/nama saja bukan otorisasi).
    effective_at tak diberikan = sekarang (UTC); masa depan = aktivasi
    terjadwal (readback tetap candidate sampai waktunya tiba — tidak pernah
    mengklaim premature-active, bahkan +1 detik pun). Aktivasi yang valid TETAP active sampai
    perubahan state/versi eksplisit — tidak ada kedaluwarsa hari-ke-30/40.
    State ditulis atomik 0600 milik proses + receipt sha256 (bukan receipt
    asli) + integrity sha256 atas body; GET membaca via effective_policy()
    dan tahan restart tanpa edit source. Kepercayaan = kepemilikan file
    proses + gate manual; TIDAK PERNAH dipakai untuk mengaktifkan live
    dalam sprint ini (test memakai state sintetis).
    """
    if confirmed is not True or not (approved_by or "").strip():
        raise PolicyError("aktivasi butuh confirmed=True dan approved_by eksplisit")
    if not _valid_receipt(gate_receipt):
        raise PolicyError("aktivasi butuh gate_receipt eksplisit (bukti gate diterima)")
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if effective_at is None:
        stamp = base.isoformat(timespec="seconds")
    else:
        parsed = _parse_ts(effective_at)
        if parsed is None:
            raise PolicyError("effective_at bukan ISO8601 UTC yang valid")
        stamp = parsed.isoformat(timespec="seconds")
    body = {
        "state_version": STATE_VERSION,
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "status": STATUS_ACTIVE,
        "effective_at": stamp,
        "approved_by": approved_by.strip(),
    }
    record = {**body, "gate_receipt_sha256": hashlib.sha256(
        gate_receipt.strip().encode()).hexdigest()}
    record["integrity_sha256"] = _state_integrity_hash(
        body, _STATE_INTEGRITY_KEYS
    )
    _atomic_write_json(_state_path(state_file), record)
    return dict(body)


def effective_policy(*, state_file: str | None = None,
                      now: datetime | None = None) -> dict[str, Any]:
    """GET /api/policy membaca ini: default candidate/null kecuali state
    aktivasi valid (versi cocok, receipt hash + integrity utuh, effective_at
    sudah tiba). Aktivasi valid TETAP active melewati +30/+40 hari sampai
    perubahan state/versi eksplisit; effective_at masa depan = terjadwal
    (candidate sampai waktunya tiba, tak pernah premature-active —
    future = terjadwal walaupun hanya +1 detik).
    State v1.0.0/v1.0.1 yang valid (hash lama menyertakan consent_version)
    divalidasi lalu ditulis ulang ke format sekarang tanpa consent_version.
    Hilang/rusak/diutak-atik/versi-beda = candidate (fail-closed). Tanpa
    efek samping import; tanpa tulis source."""
    default = current_policy()
    dest = _state_path(state_file)
    try:
        st = dest.lstat()
        if stat.S_ISLNK(st.st_mode) or st.st_uid != os.geteuid() \
                or stat.S_IMODE(st.st_mode) & 0o077 or not stat.S_ISREG(st.st_mode):
            return default
        content = dest.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return default
    try:
        parsed_record = json.loads(content)
    except ValueError:
        return default
    if not isinstance(parsed_record, dict):
        return default
    rec_raw: dict[Any, Any] = parsed_record  # type: ignore[assignment]
    rec_pairs: list[tuple[Any, Any]] = list(rec_raw.items())
    data: dict[str, Any] = {k: v for k, v in rec_pairs if isinstance(k, str)}
    if (
        data.get("terms_version") != TERMS_VERSION
        or data.get("privacy_version") != PRIVACY_VERSION
        or data.get("status") != STATUS_ACTIVE
    ):
        return default
    if data.get("state_version") != STATE_VERSION:
        return default
    stamp_obj = data.get("effective_at")
    approved_obj = data.get("approved_by")
    receipt_obj = data.get("gate_receipt_sha256")
    integrity_obj = data.get("integrity_sha256")
    stamp = stamp_obj if isinstance(stamp_obj, str) else ""
    approved = approved_obj if isinstance(approved_obj, str) else ""
    receipt_hash = receipt_obj if isinstance(receipt_obj, str) else ""
    integrity_hash = integrity_obj if isinstance(integrity_obj, str) else ""
    if not stamp or not approved.strip():
        return default
    parsed = _parse_ts(stamp)
    if parsed is None:
        return default
    base = now if now is not None else datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    if parsed > base:
        return default
    if len(receipt_hash) != 64 or not re.fullmatch(r"[0-9a-f]{64}", receipt_hash):
        return default
    current_hash = _state_integrity_hash(data, _STATE_INTEGRITY_KEYS)
    if integrity_hash != current_hash:
        legacy_valid = (
            data.get("consent_version") == _LEGACY_CONSENT_VERSION
            and len(integrity_hash) == 64
            and bool(re.fullmatch(r"[0-9a-f]{64}", integrity_hash))
            and integrity_hash == _state_integrity_hash(
                data, _LEGACY_STATE_INTEGRITY_KEYS
            )
        )
        if not legacy_valid:
            return default
        migrated = {
            **{k: data[k] for k in _STATE_INTEGRITY_KEYS},
            "gate_receipt_sha256": receipt_hash,
            "integrity_sha256": current_hash,
        }
        try:
            _atomic_write_json(dest, migrated)
        except (OSError, PolicyError) as exc:
            logging.getLogger(__name__).warning(
                "legacy policy state validated but could not be rewritten: %s", exc
            )
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "status": STATUS_ACTIVE,
        "effective_at": stamp,
    }


def activate_policy(*, confirmed: bool, approved_by: str,
                    effective_at: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Aktivasi runtime eksplisit yang dilindungi — tidak dipanggil route mana pun.

    Memerlukan konfirmasi eksplisit + penanggung jawab; tanpa keduanya
    selalu ditolak. Tanggal berlaku yang tidak diberikan = sekarang (UTC);
    tidak ada tanggal yang dikarang untuk status candidate.
    """
    if confirmed is not True or not approved_by.strip():
        raise PolicyError("aktivasi butuh confirmed=True dan approved_by eksplisit")
    if effective_at is None:
        base = now if now is not None else datetime.now(timezone.utc)
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        stamp = base.isoformat(timespec="seconds")
    elif _parse_ts(effective_at) is None:
        raise PolicyError("effective_at bukan ISO8601 UTC yang valid")
    else:
        stamp = effective_at
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "status": STATUS_ACTIVE,
        "effective_at": stamp,
    }
