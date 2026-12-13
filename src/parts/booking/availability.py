"""Booking — the availability dispatcher and its per-vertical helpers.

Part of the :mod:`src.booking` split; the facade re-exports every name here.
"""

from __future__ import annotations

from src.parts.booking.context import tenant_calendar_cfg
from src.parts.booking.times import _hour_of, _hours_window, _iso_date, _jam_normalized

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
        from src.booking import _gcal_client  # late-bound: tests patch it on the facade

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
