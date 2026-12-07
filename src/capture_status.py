"""Kontrak status hasil capture (A2 VOICE-REFACTOR-20261107).

Satu pemilik klasifikasi hasil tool capture (dict dari `src/ticket.py`,
`src/tools.py`, atau adapter) menjadi status canonical yang bisa dirender
per channel. Deterministik; tanpa model, jaringan, atau DB.

Status:
  - ``tersimpan``: tulis DB sukses (id tiket ada) — boleh sebut detail yang
    benar-benar tersimpan (``slots``).
  - ``tidak_tersimpan``: keadaan pasti belum tersimpan (validasi, args rusak,
    db_unavailable, penanda ``tidak_tersimpan``) — bahasa jujur, tanpa janji
    penerusan/pencatatan.
  - ``status_staf_final``: tiket sudah final oleh staf — keputusan staf diakui,
    bukan dilaporkan gagal tersimpan (R05).
  - ``di_luar_jam_buka``: ditolak guard jam buka tenant — instruksi jam buka
    diteruskan utuh (kontrak UAT 20 Okt).
  - ``tak_pasti``: timeout — side effect mungkin sudah terjadi; tidak klaim
    salah satu dan tidak blind retry (R04).
"""

from __future__ import annotations

SAVED = "tersimpan"
NOT_SAVED = "tidak_tersimpan"
OUTSIDE_HOURS = "di_luar_jam_buka"
STAFF_FINAL = "status_staf_final"
UNCERTAIN = "tak_pasti"

_TIMEOUT_MARK = "timed out"
_STAFF_FINAL_PREFIX = "tiket_status_"

# Slot yang boleh diulang sebagai fakta tercatat pada respons suara.
# Di luar daftar ini (mis. kebutuhan panjang) tidak untuk diecho.
ECHO_FIELDS: tuple[str, ...] = ("nama", "tanggal", "jam", "pax")


def status_of(result: object) -> str | None:
    """Klasifikasi hasil tool capture menjadi status canonical."""
    if not isinstance(result, dict):
        return None
    if result.get("outside_hours"):
        return OUTSIDE_HOURS
    if result.get("tidak_tersimpan"):
        error = str(result.get("error") or "")
        if error.startswith(_STAFF_FINAL_PREFIX):
            return STAFF_FINAL
        return NOT_SAVED
    if result.get("ok"):
        return SAVED
    error = str(result.get("error") or "")
    if _TIMEOUT_MARK in error:
        return UNCERTAIN
    return NOT_SAVED


def is_staff_final_error(error: str) -> bool:
    """Status staf final disandikan ``tiket_status_<status>`` di error."""
    return str(error or "").startswith(_STAFF_FINAL_PREFIX)


def saved_detail(result: dict) -> dict[str, str]:
    """Detail canonical yang benar-benar tersimpan (dari hasil tool, bukan
    argumen model) — hanya field pada ``ECHO_FIELDS`` yang ada isinya."""
    slots = result.get("slots")
    if not isinstance(slots, dict):
        return {}
    out: dict[str, str] = {}
    for key in ECHO_FIELDS:
        value = slots.get(key)
        if value is not None and str(value).strip():
            out[key] = str(value)
    return out
