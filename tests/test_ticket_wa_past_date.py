"""LF-074: a relative date that is already over is never confirmed as final."""
from datetime import datetime, timedelta, timezone

from src import ticket_wa


def test_besok_recorded_days_ago_asks_for_a_new_date():
    created = (datetime.now(timezone.utc) - timedelta(days=3)).replace(hour=6)
    d = ticket_wa.build_draft("confirm", {"nama": "Rina", "tanggal": "besok", "jam": "19.00", "pax": 4},
                              created_at=created.isoformat(), hours_state="inside")
    assert d["clarification"] is True and d["missing"] == ["lewat"] and "sudah lewat" in d["message"]


def test_future_date_still_confirms():
    created = datetime.now(timezone.utc).replace(hour=6)
    d = ticket_wa.build_draft("confirm", {"nama": "Rina", "tanggal": "lusa", "jam": "19.00"},
                              created_at=created.isoformat(), hours_state="inside")
    assert d["clarification"] is False and "sudah kami konfirmasi" in d["message"]


def test_spoken_dates_resolve():  # LF-075
    r = ticket_wa.resolve_request_date
    assert r("tanggal sepuluh", "2037-11-04 03:00:00")["date"] == "2037-11-10"
    assert r("tgl 2", "2037-11-04 03:00:00")["date"] == "2037-12-02"
    assert r("tanggal 3", "2037-12-20 03:00:00")["date"] == "2038-01-03"
    assert r("dua puluh satu november", "2037-11-04 03:00:00")["date"] == "2037-11-21"
    assert r("tanggal 31", "2037-11-04 03:00:00")["basis"] == "unclear"  # 31 Nov does not exist
    assert r("besok", "2037-11-04 03:00:00")["date"] == "2037-11-05"
