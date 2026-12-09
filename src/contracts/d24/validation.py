"""Shared slug, text, mapping, and number validators for the D-24 contracts."""

from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

_SLUG_RE = re.compile(r"^[a-z0-9_]{1,40}$")
"""Slug internal untuk ``node_id`` (kontrak §2.3: hanya huruf kecil/angka/_)."""

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
"""Identifier katalog (template/SOP/kriteria/skenario) — boleh bertanda hubung.

CONTRACTS §3.2/§4.1/§4.3/§4.7 memakai id seperti ``klinik-kesehatan``,
``sop-komplain``, dan ``tanya-jam``; menolak tanda hubung akan membuat katalog
beku tidak bisa dimuat.
"""


def _require_slug(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not _SLUG_RE.match(text):
        raise ValueError(
            f"{field_name} harus memakai huruf kecil, angka, atau garis bawah (maks 40 karakter)"
        )
    return text


def _require_identifier(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not _ID_RE.match(text):
        raise ValueError(
            f"{field_name} must use lowercase letters, digits, underscores, or "
            "hyphens (max 64 characters)"
        )
    return text


def _slugify(value: Any, *, fallback: str = "langkah") -> str:
    text = re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")[:40]
    return text or fallback


def _normalize_identifier(value: Any, *, fallback: str) -> str:
    """Pertahankan id yang sudah valid apa adanya; selain itu slugify.

    Dipakai ``from_dict`` supaya ``sop-komplain`` tetap ``sop-komplain``
    (bukan diam-diam menjadi ``sop_komplain``).
    """
    text = str(value or "").strip()
    if _ID_RE.match(text):
        return text
    return _slugify(text, fallback=fallback)


def _require_text(value: Any, field_name: str, *, min_len: int = 1, max_len: int = 200) -> str:
    text = str(value or "").strip()
    if len(text) < min_len:
        raise ValueError(f"{field_name} is required")
    if len(text) > max_len:
        raise ValueError(f"{field_name} is limited to {max_len} characters")
    return text


def _reject_unknown(data: Mapping[str, Any], allowed: set[str], *, prefix: str = "") -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        label = f"{prefix}: " if prefix else ""
        raise ValueError(f"{label}pengaturan tidak dikenal: {', '.join(unknown)}")


def _optional_mapping(value: Any, label: str) -> Mapping[str, Any]:
    """Bagian opsional blueprint: absen → ``{}``, bukan objek → ValueError Indonesia."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} harus berupa objek")
    return value


def _mapping_row(row: Any, label: str) -> Mapping[str, Any]:
    """Satu baris daftar (langkah, SOP, aksi) wajib berupa objek."""
    if not isinstance(row, Mapping):
        raise ValueError(f"{label} harus berupa objek")
    return row


def _rows(value: Any, label: str) -> tuple[Any, ...]:
    """Daftar baris dari JSON; string bukan daftar (jangan dipecah per karakter)."""
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{label} harus berupa daftar")
    return tuple(value)


def _id_number(value: float) -> str:
    """Format angka gaya Indonesia untuk pesan validasi (0,7 bukan 0.7)."""
    return f"{value:g}".replace(".", ",")


def _number(
    value: Any,
    field_name: str,
    *,
    low: float,
    high: float,
    unit: str = "",
) -> float:
    """Konversi angka dari JSON/form dengan pesan ValueError bahasa Indonesia."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} harus berupa angka") from None
    if not math.isfinite(number):
        raise ValueError(f"{field_name} harus berupa angka")
    if not low <= number <= high:
        raise ValueError(
            f"{field_name} harus antara {_id_number(float(low))} dan "
            f"{_id_number(float(high))}{unit}"
        )
    return number
