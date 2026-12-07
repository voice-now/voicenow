"""B2B-06 — Booking engine generik: profil per vertikal + 5 verb.

Satu engine untuk SEMUA vertikal. Slot, resource noun, dan sumber availability
datang dari ``data/profiles/<vertical>.yaml``; verb-nya fungsi polos
``(args, profile) -> dict`` dengan ``{"ok": bool, ...}`` (guardrails §2.1 —
tanpa class/framework). Confirm gate ``create_booking`` DITEGAKKAN di sini
(kode), bukan lewat disiplin LLM: tanpa ``confirmed is True`` atau dengan slot
kurang → tidak ada tulis DB.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from contextvars import ContextVar
from pathlib import Path

import yaml

PROFILES_PATH = Path("data/profiles")

# BT-02 — server-side vertical pinning. ContextVar diisi pemanggil panggilan
# (bridge/pipeline untuk call tenant in-process); TENANT_VERTICAL env dipakai
# container tenant per-proses. Urutan resolusi (active_vertical):
#   contextvar  >  env TENANT_VERTICAL  >  args.vertical (LLM, jalur legacy)
#   >  "villa". Pin server SELALU mengalahkan tebakan LLM.
vertical_var: ContextVar[str | None] = ContextVar("vertical", default=None)

# B-01 (kalender per-tenant): config kalender tenant (dict dari
# agent_config.calendar — {enabled, calendar_id, tz_offset}) atau None.
# Diisi Orchestrator.run() di thread eksekusi; env TENANT_CALENDAR_ID dipakai
# container tenant. None = fallback perilaku lama (GCAL_CALENDAR_ID env).
tenant_calendar_var: ContextVar[dict | None] = ContextVar("tenant_calendar", default=None)


def tenant_calendar_cfg() -> dict | None:
    """Config kalender tenant aktif: contextvar > env TENANT_CALENDAR_* > None.

    Return dict minimal {calendar_id, tz_offset?} atau None bila tidak ada —
    caller fallback ke jalur profil/env lama (GCAL_CALENDAR_ID).
    """
    cfg = tenant_calendar_var.get()
    if isinstance(cfg, dict) and str(cfg.get("calendar_id") or "").strip():
        return cfg
    env_cal = os.environ.get("TENANT_CALENDAR_ID", "").strip()
    if env_cal:
        return {"calendar_id": env_cal, "tz_offset": os.environ.get("TENANT_CALENDAR_TZ", "").strip() or None}
    return None


def _gcal_client(profile: dict):
    """Klien kalender untuk konteks panggilan aktif.

    Urutan: kalender tenant (contextvar/env) > jalur lama make_gcal_from_env()
    (GCAL_* env, byte-perilaku sama). Kredensial OAuth tetap platform-level
    (GCAL_CLIENT_ID/SECRET/REFRESH_TOKEN) — yang per-tenant hanya calendar_id.
    Raise RuntimeError("gcal credentials missing") bila kredensial tak ada.
    """
    from src.gcal import GCalClient, make_gcal_from_env

    cfg = tenant_calendar_cfg()
    if cfg:
        cid = os.environ.get("GCAL_CLIENT_ID")
        secret = os.environ.get("GCAL_CLIENT_SECRET")
        rt = os.environ.get("GCAL_REFRESH_TOKEN")
        if not (cid and secret and rt):
            raise RuntimeError("gcal credentials missing")
        return GCalClient(
            client_id=cid,
            client_secret=secret,
            refresh_token=rt,
            calendar_id=str(cfg["calendar_id"]).strip(),
        )
    return make_gcal_from_env()


def pinned_vertical() -> str | None:
    """Vertical yang di-pin server (contextvar > env). None bila tidak dipin."""
    v = vertical_var.get()
    if v and str(v).strip():
        return str(v).strip()
    env = os.environ.get("TENANT_VERTICAL", "").strip()
    return env or None


def active_vertical(args: dict | None = None) -> str:
    """Resolusi vertical final untuk satu tool call. Selalu return profil yang
    bisa di-load (fallback villa bila nilai tidak dikenal)."""
    v = pinned_vertical()
    if not v and args:
        raw = str(args.get("vertical") or "").strip()
        if raw:
            v = raw
    if not v:
        return "villa"
    try:
        load_profile(v)
        return v
    except (FileNotFoundError, ValueError):
        return "villa"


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


# ----- helpers availability -----------------------------------------------------

_HOURS_RE = re.compile(r"(\d{1,2})[:.]\d{2}\s*-\s*(\d{1,2})[:.]\d{2}")
_HOUR_RE = re.compile(r"\d{1,2}")


def _hours_window(hours: str) -> tuple[int, int] | None:
    m = _HOURS_RE.search(hours or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _hour_of(jam) -> int | None:
    """Jam pertama yang muncul di ucapan caller ('19.00', 'jam 7 malam') → int."""
    m = _HOUR_RE.search(str(jam or ""))
    return int(m.group()) if m else None


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _iso_date(tanggal) -> str | None:
    """Return ISO YYYY-MM-DD kalau pattern cocok, else None. Caller stores
    tanggal APA ADANYA — kita cuma lookup DB kalau caller mengirim ISO."""
    if not tanggal:
        return None
    return tanggal if _ISO_DATE_RE.match(str(tanggal).strip()) else None


def _jam_normalized(jam: str | None) -> str | None:
    """Normalisasi '19.00' / 'jam 7 malam' → '19:00' / '07:00' untuk match
    slot_label. Return None kalau tak ada jam numeric."""
    if not jam:
        return None
    h = _hour_of(jam)
    return f"{h:02d}:00" if h is not None else None


# ----- 5 verb: (args, profile) -> dict ------------------------------------------


def _availability_gcal(args: dict, profile: dict, vertical: str) -> dict:
    """Sales: Google Calendar FreeBusy. No pax needed.

    B-01: kalender per-tenant — calendar_id & tz dari config tenant aktif
    (tenant_calendar_cfg) mengalahkan profil/env; tanpa config tenant,
    perilaku lama (make_gcal_from_env) dipakai apa adanya.
    """
    date_iso = _iso_date(args.get("tanggal"))
    jam_norm = _jam_normalized(args.get("jam"))
    avail_cfg = profile.get("availability") or {}
    cal_cfg = tenant_calendar_cfg()
    tz = (
        (cal_cfg.get("tz_offset") or "").strip()
        if cal_cfg
        else ""
    ) or avail_cfg.get("tz_offset", "+07:00")
    if not date_iso or jam_norm is None:
        return {
            "ok": True,
            "vertical": vertical,
            "available": None,
            "reason": (
                "tanggal/jam belum terbaca — sebutkan tanggal (YYYY-MM-DD) "
                "dan jam (HH.MM) untuk cek kalender."
            ),
        }
    h = int(jam_norm.split(":")[0])
    h_next = (h + 1) % 24
    time_min = f"{date_iso}T{jam_norm}:00{tz}"
    time_max = f"{date_iso}T{h_next:02d}:00{tz}"
    try:
        busy = _gcal_client(profile).freebusy(time_min=time_min, time_max=time_max)
    except RuntimeError as e:
        err = str(e)
        if err == "gcal credentials missing":
            return {"ok": False, "error": "gcal credentials missing"}
        return {"ok": False, "error": "gcal_unavailable"}
    if busy:
        return {
            "ok": True,
            "vertical": vertical,
            "tanggal": args.get("tanggal"),
            "jam": args.get("jam"),
            "available": False,
            "reason": f"calendar busy at {jam_norm} ({len(busy)} slot konflik).",
        }
    return {
        "ok": True,
        "vertical": vertical,
        "tanggal": args.get("tanggal"),
        "jam": args.get("jam"),
        "available": True,
    }


def _availability_pax(args: dict, profile: dict, vertical: str, pax: int | None) -> dict:
    """Villa: pax_filter + cek blackout dari resource_schedule."""
    if pax is None:
        return {"ok": False, "error": "pax belum diketahui"}
    date_iso = _iso_date(args.get("tanggal"))
    if date_iso:
        try:
            from src.storage import find_schedule

            rows = find_schedule("villa", date_iso)
        except Exception:
            return {"ok": False, "error": "db_unavailable"}
        if rows and any(r["blackout"] for r in rows):
            return {
                "ok": True,
                "vertical": vertical,
                "tanggal": args.get("tanggal"),
                "available": False,
                "reason": f"villa tutup untuk tanggal {args.get('tanggal')} (maintenance).",
            }
    from src.prompts.knowledge import load_yaml

    try:
        data = load_yaml()
        rooms = data.get("offerings") or data.get("rooms") or []
        has_pax = any(r.get("pax") is not None for r in rooms)
        if has_pax:
            options = [r["name"] for r in rooms if r.get("pax") is not None and int(r["pax"]) >= pax]
        else:
            fallback = (
                profile.get("slots", {}).get("room_pref", {}).get("options")
                or [r["name"] for r in rooms]
                or ["Deluxe", "Private Pool Villa"]
            )
            options = list(fallback)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    avail = profile.get("availability") or {}
    return {
        "ok": True,
        "vertical": vertical,
        "tanggal": args.get("tanggal"),
        "pax": pax,
        "available": bool(options),
        "options": options,
        "caveat": avail.get("caveat", ""),
    }


def _availability_hours(args: dict, profile: dict, vertical: str, pax: int | None) -> dict:
    """Restaurant: jam dalam jam buka + capacity/blackout dari resource_schedule."""
    hours = (profile.get("availability") or {}).get("hours", "")
    jam = args.get("jam")
    hour = _hour_of(jam)
    if hour is None:
        return {
            "ok": True,
            "vertical": vertical,
            "available": None,
            "reason": "jam tidak terbaca — tanyakan ulang (mis. 19.00)",
        }
    window = _hours_window(hours)
    if window and not (window[0] <= hour < window[1]):
        return {
            "ok": True,
            "vertical": vertical,
            "available": False,
            "reason": f"restoran tutup jam itu. Jam buka {hours}.",
        }
    date_iso = _iso_date(args.get("tanggal"))
    jam_norm = _jam_normalized(jam)
    if date_iso:
        try:
            from src.storage import find_schedule

            rows = find_schedule("restaurant", date_iso, slot_label=jam_norm)
            if not rows and jam_norm is not None:
                rows = find_schedule("restaurant", date_iso)
        except Exception:
            return {"ok": False, "error": "db_unavailable"}
        if not rows:
            return {
                "ok": True,
                "vertical": vertical,
                "available": False,
                "reason": f"jadwal belum tersedia untuk tanggal {args.get('tanggal')}. Silakan pilih tanggal lain.",
            }
        if any(r["blackout"] for r in rows):
            return {
                "ok": True,
                "vertical": vertical,
                "available": False,
                "reason": f"tutup untuk tanggal {args.get('tanggal')} (libur/maintenance).",
            }
        if pax is not None:
            matching = [r for r in rows if r["slot_label"] == jam_norm]
            candidates = matching or rows
            full = all((r["capacity"] or 0) < pax for r in candidates)
            if full:
                alts = [r["slot_label"] for r in rows if (r["capacity"] or 0) >= pax and not r["blackout"]][:2]
                if alts:
                    return {
                        "ok": True,
                        "vertical": vertical,
                        "available": False,
                        "reason": f"penuh jam {jam}. Coba {' atau '.join(alts)}.",
                    }
                return {
                    "ok": True,
                    "vertical": vertical,
                    "available": False,
                    "reason": f"penuh jam {jam}.",
                }
    return {"ok": True, "vertical": vertical, "available": True, "jam": jam}


def check_availability(args: dict, profile: dict) -> dict:
    """Dispatcher tipis — delegasi ke helper per vertikal.

    Aturan slot/blackout identik dengan sebelum refactor (hanya dipindah).
    BT-01: vertical support (availability.mode: none — retail/logistik) tidak
    punya kalender; tool ini tak masuk daftar tools profil, guard ini hanya
    lapisan pertahanan bila LLM tetap memanggil.
    """
    mode = (profile.get("availability") or {}).get("mode")
    vertical = profile["vertical"]
    if mode == "gcal_freebusy":
        return _availability_gcal(args, profile, vertical)
    if mode == "none":
        return {
            "ok": True,
            "vertical": vertical,
            "available": True,
            "note": (
                "vertical ini tanpa kalender booking — jawab dari informasi "
                "bisnis dan catat permintaan via create_ticket."
            ),
        }
    try:
        pax = int(args["pax"]) if args.get("pax") is not None else None
    except (TypeError, ValueError):
        return {"ok": False, "error": f"pax tidak valid: {args.get('pax')!r}"}
    if mode == "pax_filter":
        return _availability_pax(args, profile, vertical, pax)
    if mode == "hours_stub":
        return _availability_hours(args, profile, vertical, pax)
    return {"ok": False, "error": f"availability mode tidak dikenal: {mode!r}"}


def find_bookings(args: dict, profile: dict) -> dict:
    """Cari booking milik caller by nama/tanggal (maks 5), satu vertikal."""
    from src.storage import find_bookings as _find

    rows = _find(
        nama=args.get("nama"),
        tanggal=args.get("tanggal"),
        resource_type=profile["vertical"],
        limit=5,
    )
    return {"ok": True, "count": len(rows), "bookings": rows}


def create_booking(args: dict, profile: dict) -> dict:
    """GATE: butuh ``confirmed is True`` DAN semua slot required valid.
    Kalau tidak → tidak menulis DB, hanya lapor yang kurang."""
    missing, invalid = slot_errors(profile, args)
    if args.get("confirmed") is not True or missing or invalid:
        return {
            "ok": False,
            "error": "belum lengkap/belum konfirmasi",
            "missing": missing + invalid,
            "confirmed": args.get("confirmed"),
        }
    from src.call_context import call_id_var
    from src.storage import save_booking

    slots = {k: v for k, v in args.items() if k in (profile.get("slots") or {})}
    bid = save_booking(
        call_id=call_id_var.get() or "unknown",
        resource_type=profile["vertical"],
        slots=slots,
    )
    return {"ok": True, "id": bid, "resource_type": profile["vertical"], "slots": slots}


def update_booking(args: dict, profile: dict) -> dict:
    """Ubah booking by `id` (hasil find_bookings). Id salah → ok False."""
    from src.storage import update_booking as _update

    bid = args.get("id")
    if bid is None:
        return {
            "ok": False,
            "error": "id wajib — cari lewat find_bookings dulu",
            "missing": ["id"],
        }
    fields = {k: v for k, v in args.items() if k in (profile.get("slots") or {})}
    if not fields:
        return {"ok": False, "error": "tidak ada field yang diubah"}
    try:
        row = _update(int(bid), fields)
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, **row}


def escalate(args: dict, profile: dict) -> dict:
    """Pass-through lama — SSE emission tetap di orchestrator/pipeline."""
    return {"ok": True, "escalation": True, "reason": args.get("reason", "")}


# ----- selftest -----------------------------------------------------------------


def _selftest() -> int:
    db = f"/tmp/b2b06-booking-selftest-{os.getpid()}.db"
    os.environ["VOICE_AGENT_DB"] = db
    from src import storage as _storage

    _storage.DB_PATH = Path(db)
    _storage.init_db()  # tabel bookings ada sejak awal → assert "gate tak menulis" bisa bedakan 0 vs tak-ada-tabel

    villa = load_profile("villa")
    resto = load_profile("restaurant")
    assert villa["resource_noun"] == "villa" and resto["resource_noun"] == "meja"
    assert missing_required_slots(villa, {}) == ["nama", "tanggal", "pax"]
    assert missing_required_slots(resto, {"nama": "A", "tanggal": "Sabtu", "jam": "19.00", "pax": 4}) == []

    # check_availability villa: pax_filter + caveat jujur.
    r = check_availability({"tanggal": "15 Agustus", "pax": 2}, villa)
    assert r["ok"] and r["available"] and set(r["options"]) == {"Deluxe", "Private Pool Villa"}, r
    assert r["caveat"], "caveat harus disertakan"
    assert check_availability({"tanggal": "15 Agustus", "pax": 12}, villa)["available"] is False
    assert check_availability({"tanggal": "x"}, villa)["ok"] is False, "pax kosong harus gagal"

    # check_availability restaurant: hours stub.
    r = check_availability({"jam": "19.00"}, resto)
    assert r["ok"] and r["available"] is True, r
    r = check_availability({"jam": "23.00"}, resto)
    assert r["ok"] and r["available"] is False and "tutup" in r["reason"], r
    assert check_availability({"jam": "nanti malam"}, resto)["available"] is None

    # GATE: tanpa confirmed → tolak, TIDAK menulis DB.
    tok = _call_id("selftest-gate")
    full = {"nama": "Budi", "tanggal": "20 Agustus", "pax": 4, "vertical": "restaurant"}
    r = create_booking(dict(full, confirmed=True), resto)
    assert r["ok"] is False and "jam" in r["missing"] and r["missing"] == ["jam"], r
    r = create_booking(dict(full, jam="19.00"), resto)  # lengkap tapi belum confirmed
    assert r["ok"] is False and "belum lengkap/belum konfirmasi" in r["error"], r
    r = create_booking(dict(full, jam="19.00", pax=99, confirmed=True), resto)
    assert r["ok"] is False and any("pax" in m for m in r["missing"]), r
    assert _booking_rows(db) == 0, "gate harus tidak menulis DB"

    # Lolos gate → tersimpan + find round-trip + update.
    r = create_booking(dict(full, jam="19.00", area="outdoor", confirmed=True), resto)
    assert r["ok"] and r["id"] > 0 and r["resource_type"] == "restaurant", r
    found = find_bookings({"nama": "Budi", "vertical": "restaurant"}, resto)
    assert found["count"] == 1 and found["bookings"][0]["slots"]["jam"] == "19.00", found
    assert find_bookings({"nama": "Budi"}, villa)["count"] == 0, "cross-vertical bocor"

    r = update_booking({"id": r["id"], "pax": 6}, resto)
    assert r["ok"] and r["slots"]["pax"] == 6 and r["slots"]["jam"] == "19.00", r
    assert update_booking({"id": 999999, "pax": 1}, resto)["ok"] is False
    assert update_booking({"pax": 1}, resto)["ok"] is False, "tanpa id harus tolak"

    assert escalate({"reason": "minta staf"}, resto) == {
        "ok": True, "escalation": True, "reason": "minta staf",
    }
    _call_id_reset(tok)
    os.unlink(db)
    print("[booking] ALL ASSERTIONS PASSED")
    return 0


def _call_id(value: str):
    from src.call_context import call_id_var

    return call_id_var.set(value)


def _call_id_reset(tok) -> None:
    from src.call_context import call_id_var

    call_id_var.reset(tok)


def _booking_rows(db: str) -> int:
    import sqlite3

    conn = sqlite3.connect(db)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0])
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="B2B-06 booking engine (selftest).")
    p.add_argument("--selftest", action="store_true", help="assert offline, tanpa API")
    args = p.parse_args(argv)
    if args.selftest:
        return _selftest()
    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
