#!/usr/bin/env python3
"""Self-check for the default/s2s/tenant prompt shapes.

Historically the ``__main__`` block of ``src/prompts/sections.py``. Run with::

    python scripts/prompt_sections_smoke.py

It asserts the English default, the Indonesian opt-in, the S2S section list and
the live KB rendering; failures print the offending prompt prefix.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.prompts.sections import _kb_address, _render_waktu, build_system_prompt  # noqa: E402


def main() -> None:
    import os

    from src.prompts.tts import tts_markup_allowed
    from src.prompts.templates import contoh_dialog, personality_block

    # English-first: the default build is English, and locale="id" must still
    # render the tuned Indonesian instruction set byte-for-byte.
    prompt = build_system_prompt()                    # default = en
    prompt_id = build_system_prompt(locale="id")      # opt-in = Indonesian
    assert "## PERSONA" in prompt and "## PERSONA" in prompt_id, prompt[:200]
    for _section in ("## ATURAN_BICARA", "## KONFIRMASI", "## ANGKA", "## WAKTU", "## TOOL"):
        assert _section in prompt, _section
        assert _section in prompt_id, _section
    assert "## BAHASA" in prompt and "## BAHASA" in prompt_id, "BAHASA section must be present"

    # --- English default ---------------------------------------------------
    assert "SPEAK RULES" in prompt, "default prompt must be English"
    assert "FORMAT SUARA" not in prompt, "Indonesian TTS rule leaked into the English prompt"
    assert "You are " in prompt.split("## ATURAN_BICARA")[0], prompt[:200]
    assert "SPECIAL SITUATIONS" in prompt
    assert "EXAMPLE ANSWER STYLE" in prompt
    assert "Answer briefly like staff on the phone" in prompt
    assert "A filler must not replace content" in prompt
    assert "emoji" in prompt.lower()
    assert "markdown" in prompt.lower()
    # VP-04: MARKUP_RULES hanya saat TTS memutarnya (MiniMax speech-2.8).
    if tts_markup_allowed():
        assert "VOICE MARKUP (TTS)" in prompt
        assert "<#0.3#>" in prompt and "<#0.5#>" in prompt
        assert "at most ONE per turn, only before important info" in prompt
        assert "Do not stack a pause" in prompt
        assert "follow the sound-tag rules above" in prompt
    else:
        assert "VOICE MARKUP (TTS)" not in prompt
    # VP-04: per-tone markup in the English blocks.
    assert '\"!\"' in personality_block("antusias", locale="en")
    assert "(chuckle)" in personality_block("antusias", locale="en")
    assert '\"!\"' in personality_block("ramah", locale="en")
    assert "No tags" in personality_block("formal", locale="en")
    assert personality_block("antusias", _kb_address(), locale="en") in build_system_prompt(tone="antusias")
    assert "(chuckle)" in build_system_prompt(tone="antusias")
    for _kak_snippet in ("Sapaan casual", '"iya Kak"', "Sapaan: Kak"):
        assert _kak_snippet not in prompt, _kak_snippet
    # CTX-03: English demo context by default; Indonesian via demo_locale.
    assert "## KONTEKS_PANGGILAN" not in prompt
    _p_pricing = build_system_prompt(demo_context="pricing")
    assert "## KONTEKS_PANGGILAN" in _p_pricing
    assert "pricing page" in _p_pricing
    assert "halaman harga" in build_system_prompt(demo_context="pricing", demo_locale="id")
    assert "## KONTEKS_PANGGILAN" in build_system_prompt("price", demo_context="pricing")
    assert "pricing page" in build_system_prompt(demo_context="pricing", demo_locale="en")
    # Passing locale="id" should carry the demo context over to Indonesian.
    assert "halaman harga" in build_system_prompt(demo_context="pricing", locale="id")
    # Legacy global example is still capture-only (no old-world availability).
    assert "[tool: create_ticket" in contoh_dialog("id")
    assert "masih dengan saya" in contoh_dialog("id")
    assert "navigate_browser" not in contoh_dialog("en")
    assert "still here" in contoh_dialog("en")
    # Tenant/KB path: TOOL section = the 3 record tools (no check_availability).
    _tool_section = prompt.split("## TOOL", 1)[1] if "## TOOL" in prompt else ""
    assert "create_ticket" in _tool_section and "escalate" in _tool_section
    assert "check_availability" not in _tool_section

    # --- S2S variant (English default) -------------------------------------
    _p_s2s = build_system_prompt(mode="s2s")
    assert "EVERY turn" in _p_s2s and "Bahasa dikunci" not in _p_s2s
    assert "VOICE FORMAT" not in _p_s2s
    assert "## INFO_INTI" in _p_s2s and "INFO INTI" in _p_s2s
    assert "## ATURAN_BICARA" in _p_s2s and "VOICE GUIDANCE" in _p_s2s
    assert "## CONTOH_DIALOG" in _p_s2s and "## KONFIRMASI" in _p_s2s
    assert "One moment, let me check." in _p_s2s, "ack rule §6.5 hilang"
    assert _p_s2s.count("Mini repair") == 1, "repair mini must appear exactly once in S2S"
    assert "still here" in _p_s2s
    assert "digital assistant" in _p_s2s, "honest robot answer missing from S2S"
    assert "return to the topic" in _p_s2s, "out-of-topic guidance missing from S2S"
    assert "STRICTLY FORBIDDEN" not in _p_s2s
    assert "VOICE MARKUP (TTS)" not in _p_s2s and "VOICE FORMAT (TTS)" not in _p_s2s
    for _drop in ("## SITUASI", "## PENAWARAN", "## KEBIJAKAN", "## FAQ", "## LEGAL", "## PEMBAYARAN"):
        assert _drop not in _p_s2s, f"{_drop} masih dirender di S2S"
    # Pemilik 3 Nov 2026: anggaran dilonggarkan 6500 → 9000 char.
    assert len(_p_s2s) < 9000, f"prompt S2S terlalu panjang: {len(_p_s2s)}"

    # --- Indonesian opt-in (must keep the old, tuned rules) ----------------
    assert "FORMAT SUARA" in prompt_id, "TTS28-04: BICARA_RULES should contain FORMAT SUARA"
    assert "Filler natural BOLEH" in prompt_id
    assert "maksimal SATU per giliran" in prompt_id
    assert "setelah koma tengah kalimat" in prompt_id
    assert "tidak boleh menggantikan isi" in prompt_id.lower()
    assert "Dilarang: markdown" in prompt_id
    if tts_markup_allowed():
        assert "MARKUP SUARA" in prompt_id
        assert "maksimal SATU per giliran, hanya sebelum info penting" in prompt_id
        assert "pilih salah satu" in prompt_id
        assert "sesuai aturan sound tag di atas" in prompt_id
    else:
        assert "MARKUP SUARA" not in prompt_id
    assert '\"!\"' in personality_block("antusias", locale="id")
    assert "(chuckle)" in personality_block("antusias", locale="id")
    assert "Tanpa tag" in personality_block("formal", locale="id")
    assert "SITUASI KHUSUS" in prompt_id
    assert "CONTOH GAYA MENJAWAB" in prompt_id
    assert "asisten digital" in prompt_id
    assert "TATA BAHASA PROFESIONAL" in prompt_id
    assert "TANPA BAHASA GAUL" in prompt_id
    assert "Apakah Anda ingin saya sampaikan rinciannya?" in prompt_id
    assert "Apakah boleh saya jelaskan lebih lanjut?" in prompt_id
    for _kak_snippet in ("Sapaan casual", '"iya Kak"', "Sapaan: Kak", 'orangnya, Kak?"'):
        assert _kak_snippet not in prompt_id, _kak_snippet
    _p_s2s_id = build_system_prompt(mode="s2s", locale="id")
    assert "SETIAP giliran" in _p_s2s_id and "bahasa dikunci" not in _p_s2s_id
    assert "PANDUAN SUARA" in _p_s2s_id
    assert "Sebentar ya, saya lihat dulu." in _p_s2s_id
    assert _p_s2s_id.count("Perbaikan mini") == 1
    assert "masih dengan saya" in _p_s2s_id
    assert "asisten digital" in _p_s2s_id, "jawaban robot jujur hilang dari S2S"
    assert "kembali ke topik" in _p_s2s_id
    assert "DILARANG KERAS kalimat penunda" not in _p_s2s_id

    # C1: exemplar/fallback must not re-introduce banned delay phrases (NAT-08).
    for _bad in (
        "Bentar ya Kak, saya cek dulu di sistem",
        "Saya cek dulu ya Kak",
        "Give me a sec — let me check",
        "welcome drink",
    ):
        assert _bad not in prompt, _bad
    # Knowledge rendered correctly from the live KB (not hardcoded).
    from src.prompts.knowledge import load_yaml
    kb = load_yaml()
    for offering in kb["offerings"]:
        assert offering["name"] in prompt, offering["name"]
    assert kb["policies"]["checkin"] in prompt
    # B2B-07: business name in PERSONA comes from knowledge.yaml identity.
    assert f"the receptionist at {kb['identity']['name']}" in prompt, prompt[:400]
    assert f"resepsionis {kb['identity']['name']}" in prompt_id, prompt_id[:400]
    # B2B-03: WAKTU renders the active tz.key.
    tz_key = os.environ.get("AGENT_TZ", "Asia/Makassar")
    assert f"({tz_key})" in prompt, f"WAKTU section missing {tz_key}"
    assert f"({tz_key})" in prompt_id
    assert len(prompt) < 19000, f"prompt too long: {len(prompt)}"
    assert len(prompt_id) < 19000, f"id prompt too long: {len(prompt_id)}"
    assert "8–14 kata" not in prompt_id, "numeric verbosity hint must be removed"
    assert len(build_system_prompt("price")) < 14500, f"price prompt too long: {len(build_system_prompt('price'))}"
    assert "## KEBIJAKAN" not in build_system_prompt("price")
    assert "## TOOL" in build_system_prompt("price")
    assert "## TOOL" in build_system_prompt("booking")
    assert "## KEBIJAKAN" not in build_system_prompt("booking")
    assert len(build_system_prompt("price")) < len(prompt)
    print(f"[prompts.sections] OK (en length={len(prompt)}, id length={len(prompt_id)}, "
          f"tz={tz_key}, waktu={_render_waktu()[:80]}...)")

if __name__ == "__main__":
    main()
