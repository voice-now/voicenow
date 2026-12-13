"""Booking — vertical profiles, slot coercion and validation.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

from pathlib import Path

import yaml

PROFILES_PATH = Path("data/profiles")


# ----- profil ------------------------------------------------------------------


def load_profile(vertical: str) -> dict:
    """Load + validasi minimal profil vertikal. Raise FileNotFoundError bila
    vertikal tidak dikenal."""
    p = PROFILES_PATH / f"{vertical}.yaml"
    if not p.exists():
        raise FileNotFoundError(f"profile tidak ditemukan: {p}")
    with p.open("r", encoding="utf-8") as f:
        profile = yaml.safe_load(f) or {}
    if not profile.get("slots"):
        raise ValueError(f"profile {vertical}: slots kosong")
    profile.setdefault("vertical", vertical)
    return profile


def _coerce(raw, spec: dict):
    """Coerce satu slot sesuai spec. Raise TypeError/ValueError bila gagal."""
    if spec.get("type") == "int":
        return int(raw)
    return str(raw)


_OPTION_STRIP_TOKENS = frozenset({"villa", "room", "kamar", "the"})


def _option_tokens(s: str) -> frozenset:
    import re as _re

    return frozenset(
        t for t in _re.findall(r"\w+", s.casefold()) if t not in _OPTION_STRIP_TOKENS
    )


def _canonical_option(value, options) -> str | None:
    """FX-02: cocokkan nilai slot pilihan ke opsi kanonik profil.

    Model menulis nama tampilan ("Deluxe Villa", "deluxe room", "Private
    pool"), bukan enum persis — validator lama menolaknya dan booking
    Deluxe call_1790692998 gagal padahal cukup "Deluxe". Cocokkan berlapis:
    exact → casefold → set-token (buang "villa"/"room"/"kamar").
    Kembalikan opsi kanonik, atau None bila tak cocok.
    """
    if value is None:
        return None
    sval = str(value).strip()
    opts = [str(o) for o in options]
    for o in opts:
        if sval == o:
            return o
    low = sval.casefold()
    for o in opts:
        if low == o.casefold():
            return o
    vt = _option_tokens(sval)
    if not vt:
        return None
    for o in opts:
        if _option_tokens(o) == vt:
            return o
    return None


def slot_errors(profile: dict, state: dict) -> tuple[list[str], list[str]]:
    """Validasi `state` (dict slot-name → value) terhadap profil.

    Return (missing, invalid): missing = slot required belum terisi;
    invalid = nilai di luar type/min/max/options. Keduanya memblokir create.
    FX-02: nilai pilihan yang cocok setelah normalisasi ditulis balik ke
    `state` sebagai opsi kanonik (create_ticket meng-insert dari dict ini).
    """
    missing: list[str] = []
    invalid: list[str] = []
    for name, spec in (profile.get("slots") or {}).items():
        raw = state.get(name)
        if raw is None or raw == "":
            if spec.get("required"):
                missing.append(name)
            continue
        try:
            val = _coerce(raw, spec)
        except (TypeError, ValueError):
            invalid.append(f"{name}={raw} (harus {spec.get('type', 'str')})")
            continue
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None and val < lo or hi is not None and val > hi:
            invalid.append(f"{name}={val} (rentang {lo}-{hi})")
        opts = spec.get("options")
        if opts:
            canonical = _canonical_option(val, opts)
            if canonical is None:
                invalid.append(f"{name}={val} (pilihan: {', '.join(map(str, opts))})")
            else:
                state[name] = canonical
    return missing, invalid


def missing_required_slots(profile: dict, state: dict) -> list[str]:
    """Slot required yang belum terisi (state = dict slot-name → value)."""
    return [
        name
        for name, spec in (profile.get("slots") or {}).items()
        if spec.get("required") and not state.get(name)
    ]
