"""Module selftest: ``python -m src.prompts.knowledge``.

Part of the :mod:`src.prompts.knowledge` split; the facade re-exports every name here.
"""
from __future__ import annotations

from src.prompts.parts.knowledge.info import render_info_inti
from src.prompts.parts.knowledge.sections import _rupiah_short, render_section
from src.prompts.parts.knowledge.store import identity, load_yaml


def _selftest() -> None:
    # KB live sah berubah lewat PUT /api/knowledge — assert struktural diturunkan
    # dari data (bukan hardcode isi), selaras sections.py selftest pasca PR-2.

    data = load_yaml()
    assert data["identity"]["name"], data
    assert isinstance(data["offerings"], list) and data["offerings"], data
    assert data["policies"]["checkin"], data

    off_text = render_section("offerings", data)
    for o in data["offerings"]:
        assert f"- {o['name']}:" in off_text, (o["name"], off_text)
        if o.get("pax"):
            assert f"{o['pax']} orang" in off_text, (o, off_text)
        if o.get("price"):
            assert f"{_rupiah_short(o['price'])}/{o.get('unit') or 'malam'}" in off_text, (o, off_text)
        if o.get("desc"):
            assert o["desc"] in off_text, (o, off_text)

    pol_text = render_section("policies", data)
    assert data["policies"]["checkin"] in pol_text, pol_text
    assert f"{data['policies']['cancellation_days']} hari" in pol_text, pol_text

    # HUM-06: INFO INTI varian S2S (fakta yang dijawab langsung tanpa tool).
    info = render_info_inti(data)
    assert info.startswith("INFO INTI"), info
    assert data["identity"]["name"] not in info  # nama bisnis sudah di PERSONA
    assert render_info_inti({"identity": {}, "policies": {}, "offerings": [], "faq": []}) == ""

    for item in data["faq"]:
        faq_text = render_section("faq", data)
        assert item["q"] in faq_text and item["a"] in faq_text, faq_text

    # Vertikal lain: restaurant-shaped yaml, field offering beda dari villa.
    import os
    import tempfile

    RESTAURANT = """\
version: 1
identity:
  name: Warung Bu Sari
  location: Ubud, Bali
offerings:
  - id: meja-teras
    name: Meja Teras
    pax: 4
    desc: menghadap jalan, cocok grup kecil
  - id: saung
    name: Saung Bambu
    pax: 8
policies:
  checkin: "11:00"
  checkout: "22:00"
  cancellation_days: 1
faq: []
"""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        f.write(RESTAURANT)
        rest_path = f.name
    try:
        rest = load_yaml(rest_path)
        rest_text = render_section("offerings", rest)
        assert "- Meja Teras: 4 orang, menghadap jalan, cocok grup kecil" in rest_text, rest_text
        assert "- Saung Bambu: 8 orang" in rest_text, rest_text
        assert "/malam" not in rest_text and "kolam" not in rest_text, rest_text
        assert identity(rest) == {"name": "Warung Bu Sari", "location": "Ubud, Bali"}, rest
    finally:
        os.unlink(rest_path)

    # Negative: temp file tanpa identity harus raise, dan pesannya menyebut key.
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        f.write("offerings: []\npolicies: {}\nfaq: []\n")
        bad_path = f.name
    try:
        try:
            load_yaml(bad_path)
        except ValueError as e:
            assert "identity" in str(e), e
        else:
            raise AssertionError("expected ValueError for missing identity")
    finally:
        os.unlink(bad_path)

    print("[prompts.knowledge] ALL ASSERTIONS PASSED")
