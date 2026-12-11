"""English-first prompt set: English is the default, ``locale="id"`` opts in.

Every touched module keeps the complete Indonesian instruction set; these tests
pin both halves of that contract:

* building without a locale yields English text,
* ``locale="id"`` yields the tuned Indonesian text (byte-identical for the
  tenant prompt, which has its own golden in ``test_tenant_prompt_rules.py``),
* the Indonesian literal volume does not regress (a count guard that reads
  rendered output, so it is stable under internal refactors).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.prompts import intent_router as IR
from src.prompts import phrases as P
from src.prompts import sections
from src.prompts import templates as T
from src.prompts import tenant_prompt as TP

# Indonesian function words: a rendered string that matches several of these is
# Indonesian instruction text (identifiers, section names and "id"/"en" keys are
# never matched).
_ID_WORDS = re.compile(
    r"\b(yang|dan|tidak|untuk|saya|kamu|kami|kita|dengan|dari|bila|kalau|atau|"
    r"sudah|belum|jika|pada|ini|itu|akan|bisa|ada|saat|setelah|kepada|juga|hanya|"
    r"mau|tapi|lebih|sekali|silakan|terima|kasih|maaf|bahasa|jawab|penelepon|"
    r"bisnis|harga|jangan|boleh|harus|dulu|lalu|agar|secara|punya|tanpa|nya)\b",
    re.IGNORECASE,
)


def _id_hits(text: str) -> int:
    return len(_ID_WORDS.findall(text))


@pytest.fixture()
def example_kb(monkeypatch):
    """Deterministic KB for prompt builds (the repo ships only the example)."""
    kb = Path(__file__).resolve().parent.parent / "data" / "knowledge.example.yaml"
    monkeypatch.setenv("DEMO_KNOWLEDGE_PATH", str(kb))


def _tenant_cfg() -> dict:
    return {
        "agent_name": "Rina",
        "address": "Jl. Sunset No. 8",
        "personality": "ramah",
        "greeting": "Halo, Warung Sari.",
        "persona": "Ramah, profesional, dan membantu.",
        "kb_basic": {"business_hours": "Senin-Minggu 09.00-21.00", "services": "Villa & spa"},
        "rules": {
            "collect": {"name": True, "phone": True, "pax": True},
            "unsure": "escalate",
            "human_request": "transfer",
            "after_hours": "answer_note",
        },
    }


# --------------------------------------------------------------- templates ---

_TEMPLATE_BUILDERS = (
    (lambda loc: T.persona_template(loc), "You are {agent_name}", "Kamu adalah {agent_name}"),
    (lambda loc: T.staff_persona_s2s(loc), "staff member who answers the phone", "staf yang mengangkat telepon"),
    (lambda locale: T.personality_block("ramah", "profesional", locale=locale), "Professional address", "Sapaan profesional"),
    (lambda loc: T.bicara_rules(locale=loc), "SPEAK RULES", "ATURAN BICARA"),
    (lambda loc: T.situasi_rules(locale=loc), "SPECIAL SITUATIONS", "SITUASI KHUSUS"),
    (lambda loc: T.konfirmasi_rules(locale=loc), "REQUEST & RESERVATION", "PERMINTAAN & RESERVASI"),
    (lambda locale: T.konfirmasi_rules(mode="s2s", locale=locale), "you are NOT a reservation system", "BUKAN sistem reservasi"),
    (lambda loc: T.bahasa_rules(locale=loc), "LANGUAGE", "BAHASA"),
    (lambda locale: T.bahasa_rules(mode="s2s", locale=locale), "EVERY turn", "SETIAP giliran"),
    (lambda loc: T.markup_rules(loc), "VOICE MARKUP (TTS)", "MARKUP SUARA (TTS)"),
    (lambda loc: T.angka_rules(loc), "NUMBERS", "ANGKA"),
    (lambda locale: T.angka_rules_s2s(locale), "Prices, times, dates & quantities always in words", "Harga, jam, tanggal & jumlah selalu dalam kata"),
    (lambda loc: T.contoh_dialog(loc), "EXAMPLE ANSWER STYLE", "CONTOH GAYA MENJAWAB"),
    (lambda loc: T.contoh_dialog_s2s(loc), "EXAMPLE (FICTIONAL", "CONTOH (FIKTIF"),
    (lambda loc: T.panduan_suara_s2s(locale=loc), "VOICE GUIDANCE (phone", "PANDUAN SUARA (telepon"),
    (lambda loc: T.aturan_tool_s2s(loc), "TOOL RULES", "ATURAN TOOL"),
    (lambda loc: T.situasi_mini_s2s(locale=loc), "Mini repair (misheard", "Perbaikan mini (salah dengar"),
)


@pytest.mark.parametrize(("build", "en_marker", "id_marker"), _TEMPLATE_BUILDERS)
def test_template_default_is_english_and_id_locale_is_indonesian(build, en_marker, id_marker):
    default = build("en")
    indonesian = build("id")
    assert en_marker in default, default[:200]
    assert id_marker in indonesian, indonesian[:200]
    assert id_marker not in default
    assert en_marker not in indonesian


def test_unknown_locale_falls_back_to_english():
    assert T.bicara_rules(locale="fr") == T.bicara_rules(locale="en")
    assert T.konfirmasi_rules(locale=None) == T.konfirmasi_rules(locale="en")


def test_s2s_tool_descriptions_follow_locale():
    tools = [
        {"type": "function", "function": {"name": "create_ticket", "description": "id desc", "parameters": {}}},
        {"type": "function", "function": {"name": "escalate", "description": "id desc", "parameters": {}}},
    ]
    en = T.compact_tools_for_s2s(tools)
    id_ = T.compact_tools_for_s2s(tools, locale="id")
    assert en[0]["function"]["description"].startswith("Record the caller's request")
    assert id_[0]["function"]["description"].startswith("Catat permintaan penelepon")
    # Unknown tools keep their original description in both locales.
    assert T.tool_desc_s2s("unknown_tool") is None


def test_tool_schema_parameter_descriptions_follow_locale():
    import src.tools as tools

    def params(entries, name):
        entry = next(t for t in entries if t["function"]["name"] == name)
        return entry["function"]["parameters"]["properties"]

    en = params(tools.TOOLS_SCHEMA_EN, "create_ticket")
    id_ = params(tools.TOOLS_SCHEMA, "create_ticket")
    assert en["kebutuhan"]["description"].startswith("Summary of the request")
    assert id_["kebutuhan"]["description"].startswith("Ringkasan permintaan")
    # The Indonesian schema is the source of truth and is never mutated.
    assert tools.TOOLS_SCHEMA is not tools.TOOLS_SCHEMA_EN

    en_q = params(tools.TOOLS_SCHEMA_EN, "search_business_info")["query"]["description"]
    id_q = params(tools.TOOLS_SCHEMA, "search_business_info")["query"]["description"]
    assert en_q.startswith("2–6 keywords")
    assert id_q.startswith("2–6 kata kunci")

    # Locale-aware accessors: English is the default, id keeps the schema.
    en_entry = tools.tools_schema_for_names(["search_business_info"])[0]
    id_entry = tools.tools_schema_for_names(["search_business_info"], locale="id")[0]
    assert en_entry["function"]["parameters"]["properties"]["query"]["description"].startswith(
        "2–6 keywords")
    assert id_entry["function"]["parameters"]["properties"]["query"]["description"].startswith(
        "2–6 kata kunci")

    vertical_en = tools.tools_schema_for_vertical("restaurant")
    vertical_id = tools.tools_schema_for_vertical("restaurant", locale="id")
    assert params(vertical_en, "create_ticket")["nama"]["description"].startswith("Caller name")
    assert params(vertical_id, "create_ticket")["nama"]["description"].startswith("Nama penelepon")


# ------------------------------------------------------------ system prompt ---

def test_default_system_prompt_is_english(example_kb):
    prompt = sections.build_system_prompt()
    assert "SPEAK RULES" in prompt
    assert "SPECIAL SITUATIONS" in prompt
    assert "REQUEST & RESERVATION" in prompt
    for indonesian_header in (
        "ATURAN BICARA",
        "SITUASI KHUSUS",
        "PERMINTAAN & RESERVASI",
        "Kamu adalah",
        "MARKUP SUARA",
    ):
        assert indonesian_header not in prompt, indonesian_header
    # The one intentional Indonesian content left is the labelled example dialogue.
    assert "Indonesian:" in prompt
    assert _id_hits(prompt) <= 20, "English prompt still carries Indonesian instruction text"


def test_id_locale_system_prompt_keeps_indonesian(example_kb):
    prompt = sections.build_system_prompt(locale="id")
    assert "ATURAN BICARA" in prompt
    assert "SITUASI KHUSUS" in prompt
    assert "PERMINTAAN & RESERVASI" in prompt
    assert "FORMAT SUARA (TTS)" in prompt
    assert "SPEAK RULES" not in prompt
    assert _id_hits(prompt) >= 280


def test_locale_carries_demo_context_and_s2s(example_kb):
    assert "halaman harga" in sections.build_system_prompt(demo_context="pricing", locale="id")
    assert "pricing page" in sections.build_system_prompt(demo_context="pricing")
    s2s_en = sections.build_system_prompt(mode="s2s")
    s2s_id = sections.build_system_prompt(mode="s2s", locale="id")
    assert "VOICE GUIDANCE" in s2s_en and "PANDUAN SUARA" in s2s_id
    assert "One moment, let me check." in s2s_en
    assert "Sebentar ya, saya lihat dulu." in s2s_id


def test_tenant_prompt_defaults_english(example_kb):
    prompt = TP.build_tenant_system_prompt(_tenant_cfg(), "Villa Demo")
    assert "You are Rina, the receptionist at Villa Demo" in prompt
    assert "SPEAK RULES" in prompt and "SPECIAL SITUATIONS" in prompt
    # Section identifiers stay internal (## SUMBER_INFORMASI_BISNIS); the body is English.
    assert "## SUMBER_INFORMASI_BISNIS" in prompt
    assert "- Information in INFO_DASAR_BISNIS (when present)" in prompt
    assert "Kamu adalah" not in prompt
    indonesian = TP.build_tenant_system_prompt(_tenant_cfg(), "Villa Demo", locale="id")
    assert "Kamu adalah Rina" in indonesian
    assert "SUMBER_INFORMASI_BISNIS" in indonesian
    assert "- Info di INFO_DASAR_BISNIS (bila ada)" in indonesian


def test_greeting_defaults_english(monkeypatch):
    monkeypatch.setenv("AGENT_TZ", "Asia/Makassar")
    en = TP.default_greeting("Villa Demo", "Rina", "profesional")
    assert en.startswith("Hello, good ")
    assert "this is Rina from Vila Demo" in en
    id_ = TP.default_greeting("Villa Demo", "Rina", "profesional", locale="id")
    assert id_.startswith("Halo, selamat ")
    assert "dengan Rina dari Vila Demo" in id_
    assert TP.greeting_variants_for_identity("Villa Demo", "Rina", "profesional")[0].startswith("Hello")
    assert all(v.startswith("Halo") for v in TP.greeting_variants_for_identity(
        "Villa Demo", "Rina", "profesional", locale="id"))


def test_greeting_follows_the_tenant_language(monkeypatch):
    monkeypatch.setenv("AGENT_TZ", "Asia/Makassar")

    # No language configured -> English.
    en = TP.build_tenant_greeting({}, "Villa Demo", "Rina")
    assert en.startswith("Hello, good")
    assert "this is Rina from Vila Demo" in en

    # Tenant configured Indonesian -> Indonesian greeting.
    id_ = TP.build_tenant_greeting({"language": "id"}, "Villa Demo", "Rina")
    assert id_.startswith("Halo, selamat")
    assert "dengan Rina dari Vila Demo" in id_

    # "auto" and unknown values fall back to English; an explicit locale wins.
    assert TP.build_tenant_greeting({"language": "auto"}, "Villa Demo", "Rina").startswith("Hello")
    assert TP.build_tenant_greeting({"language": "fr"}, "Villa Demo", "Rina").startswith("Hello")
    assert TP.build_tenant_greeting(
        {"language": "id"}, "Villa Demo", "Rina", locale="en").startswith("Hello")

    # Variant sets used by the greeting cache follow the same rule.
    assert all(v.startswith("Hello") for v in TP.greeting_variants_for_tenant({}))
    assert all(v.startswith("Halo") for v in TP.greeting_variants_for_tenant({"language": "id"}))

    # A stored greeting is owner content: verbatim in both languages.
    assert TP.build_tenant_greeting(
        {"greeting": "Halo! Terima kasih."}, "Villa Demo", locale="en"
    ) == "Halo! Terima kasih."

    # TenantProfile.language exposes the same agent_config source.
    from src.orchestrator.whatsapp import TenantProfile

    profile = TenantProfile(tenant_id="tenant-1", agent_config={"language": "id"})
    assert profile.language == "id"
    assert TP.build_tenant_greeting(
        dict(profile.agent_config), "Villa Demo", "Rina").startswith("Halo, selamat")


def test_kb_identity_greeting_follows_the_kb_language(monkeypatch):
    monkeypatch.setenv("AGENT_TZ", "Asia/Makassar")
    from src.prompts import knowledge

    def kb(language: str | None) -> dict:
        identity = {"name": "Villa Demo", "agent_name": "Rina"}
        if language is not None:
            identity["language"] = language
        return {"identity": identity, "offerings": [], "policies": {}, "faq": []}

    with knowledge.draft_scope(kb(None)):
        assert TP.greeting_from_kb_identity().startswith("Hello, good")
        assert TP.greeting_from_kb_identity(locale="id").startswith("Halo, selamat")
        assert all(v.startswith("Hello") for v in TP.greeting_variants_from_kb_identity())

    with knowledge.draft_scope(kb("id")):
        assert TP.greeting_from_kb_identity().startswith("Halo, selamat")
        assert TP.greeting_from_kb_identity(locale="en").startswith("Hello")
        assert all(v.startswith("Halo") for v in TP.greeting_variants_from_kb_identity())


# ------------------------------------------------- vertical persona + goal ---

def test_vertical_persona_and_call_goal_follow_locale(monkeypatch):
    monkeypatch.setenv("TENANT_VERTICAL", "restaurant")
    en_persona = sections._render_persona(mode="legacy", locale="en")
    id_persona = sections._render_persona(mode="legacy", locale="id")
    assert "You are" in en_persona and "the restaurant assistant" in en_persona
    assert "Kamu adalah" in id_persona and "asisten restoran" in id_persona

    en_goal = sections._render_goal("legacy", locale="en")
    id_goal = sections._render_goal("legacy", locale="id")
    assert en_goal is not None and id_goal is not None
    assert "table reservation" in en_goal
    assert "permintaan reservasi meja" in id_goal
    # The English playbook is not a translation-by-absence: the rules travel too.
    assert "never re-ask" in en_goal
    assert "jangan" not in en_goal.casefold()


def test_tenant_prompt_vertical_is_english_by_default(example_kb):
    prompt = TP.build_tenant_system_prompt(
        {"agent_name": "Sari"}, "Warung Sari", vertical="restaurant",
    )
    assert "the restaurant assistant at Warung Sari" in prompt
    assert "table reservation" in prompt
    assert "Kamu adalah" not in prompt
    assert "asisten restoran" not in prompt

    indonesian = TP.build_tenant_system_prompt(
        {"agent_name": "Sari"}, "Warung Sari", vertical="restaurant", locale="id",
    )
    assert "asisten restoran Warung Sari" in indonesian
    assert "permintaan reservasi meja" in indonesian


# --------------------------------------------------------- flow renderer ---

def test_flow_renderer_defaults_english_and_id_locale_keeps_indonesian():
    from src.flow import render as R
    from src.flow import schema as S

    flow = S.build_flow("receptionist", "restaurant")
    tenant = {"name": "Warung Sari", "hours": {"mode": "range", "open": "10:00", "close": "22:00"}}

    en = R.render_instructions(flow, tenant=tenant, persona_name="Sari", vertical_label="restaurant")
    assert "# Context" in en and "# Business data" in en
    assert "Follow the flow below" in en
    assert "1. Greet:" in en and "Required data" in en
    assert "Never confirm availability" in en
    assert "Ikuti alur" not in en and "Data wajib" not in en
    assert "answer customer questions and record requests" in en

    id_ = R.render_instructions(
        flow, tenant=tenant, persona_name="Sari", vertical_label="restoran", locale="id",
    )
    assert "# Konteks" in id_ and "# Data bisnis" in id_
    assert "Ikuti alur di bawah" in id_ and "Data wajib" in id_
    assert "1. Menyapa:" in id_
    assert "Follow the flow below" not in id_
    assert "menjawab pertanyaan dan mencatat permintaan pelanggan" in id_

    sections_en = R.render_flow_sections(flow, tenant=tenant)
    sections_id = R.render_flow_sections(flow, tenant=tenant, locale="id")
    assert "## ALUR_AGEN" in sections_en[0] and "## ALUR_AGEN" in sections_id[0]
    assert "You are" in sections_en[0] and "Anda" in sections_id[0]


# ------------------------------------------------------ capture policy ---

def test_capture_status_instructions_follow_locale():
    from src import speech_policy as SP

    en = SP.capture_instruction(SP.SAVED, "voice", {"nama": "Sari"})
    id_ = SP.capture_instruction(SP.SAVED, "voice", {"nama": "Sari"}, locale="id")
    assert en.startswith("Recorded (nama Sari)")
    assert id_.startswith("Tercatat (nama Sari)")
    assert "konfirmasi tim" not in en
    assert "confirmation" in SP.capture_instruction(SP.SAVED, "text")
    assert "konfirmasi tim" in id_

    correction_en = SP.capture_instruction(SP.SAVED, "voice", phase="correction")
    correction_id = SP.capture_instruction(
        SP.SAVED, "voice", phase="correction", locale="id")
    assert correction_en.startswith("Correction/follow-up details saved")
    assert correction_id.startswith("Koreksi/detail susulan tersimpan")

    for status in (SP.NOT_SAVED, SP.STAFF_FINAL, SP.UNCERTAIN, SP.ESCALATED):
        for channel in ("voice", "text"):
            english = SP.capture_instruction(status, channel)
            indonesian = SP.capture_instruction(status, channel, locale="id")
            assert english != indonesian
            assert _id_hits(english) == 0, (status, channel, english)
            assert _id_hits(indonesian) > 0, (status, channel, indonesian)


# --------------------------------------------------------------- clock ---

def test_date_and_now_line_follow_locale(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from src.prompts.blocks import time as TM

    fixed = datetime(2026, 3, 4, 9, 30, tzinfo=timezone(timedelta(hours=8)))
    monkeypatch.setattr(TM, "_now", lambda tz: fixed.astimezone(tz))

    en = TM._render_tanggal_s2s()
    id_ = TM._render_tanggal_s2s(locale="id")
    assert en.startswith("Today is Wednesday, 4 March 2026 (WITA); it is now 09.30")
    assert "'tomorrow' = 5 March 2026" in en
    assert id_.startswith("Hari ini Rabu, 4 Maret 2026 (WITA)")
    assert "sekarang pukul sembilan pagi lewat tiga puluh" in id_
    assert _id_hits(en) == 0

    assert TM.render_s2s_now_line() == "Current time: Wednesday, 09.30 (WITA)."
    assert TM.render_s2s_now_line("id").startswith(
        "Waktu sekarang: Rabu, pukul sembilan pagi lewat tiga puluh")


# ------------------------------------------------------------------ phrases ---

def test_phrases_default_english_and_id_opt_in():
    assert P.ack_pool(None) == P.ack_pool("en")
    assert P.idle_pool(None) == P.idle_pool("en")
    assert P.phrase("fallback_llm", None).startswith("Sorry")
    assert P.phrase("fallback_llm", "id") == "Koneksi saya sempat terputus sebentar, boleh diulangi?"
    assert P.ack_pool(None, "profesional")[0] == "One moment, please."
    assert P.ack_pool("id", "netral")[0] == "Sebentar ya."
    # The Indonesian canonical block is untouched.
    assert P.IDLE_PROMPTS["kak"]["id"][0] == "Halo Kak, masih tersambung?"


# ------------------------------------------------------------- intent router ---

@pytest.mark.parametrize(("text", "intent"), [
    ("how much is a room?", "price"),
    ("I want to book a table", "booking"),
    ("can I cancel?", "policy"),
    ("what are your terms and conditions?", "legal"),
    ("there is a problem in my room", "support"),
    ("Berapa harga villa private pool?", "price"),
    ("mau booking tanggal besok", "booking"),
    ("kalau batal bisa refund tidak?", "policy"),
    ("ada masalah di kamar, ac rusak", "support"),
])
def test_intent_router_english_default_keeps_indonesian(text, intent):
    assert IR.detect_intent(text) == intent


def test_intent_router_id_locale_matches_indonesian_only():
    assert IR.detect_intent("how much is a room?", locale="id") == "default"
    assert IR.detect_intent("berapa harga villa?", locale="id") == "price"


# ---------------------------------------------------------------- kb_render ---

def test_kb_render_defaults_to_english_language():
    from src.prompts.kb_render import render_knowledge_yaml

    text = render_knowledge_yaml(
        tenant="acme", vertical="restaurant", agent_name="Sari",
        verbosity="seimbang", kb_basic={"services": "Nasi goreng"},
    )
    assert "language: en" in text
    text_id = render_knowledge_yaml(
        tenant="acme", vertical="restaurant", agent_name="Sari",
        verbosity="seimbang", language="id",
    )
    assert "language: id" in text_id


# ---------------------------------------------------------------- INFO INTI ---

def test_info_inti_defaults_english_and_id_locale_keeps_indonesian(example_kb):
    from src.prompts import knowledge

    data = {
        "identity": {"name": "Example", "address": "1 Example Street"},
        "policies": {"business_hours": "10.00-22.00"},
        "offerings": [],
        "faq": [],
    }
    en = knowledge.render_info_inti(data)
    assert "- Address:" in en
    assert "- Opening hours: 10.00-22.00" in en
    assert "- Alamat:" not in en and "- Jam buka:" not in en
    id_ = knowledge.render_info_inti(data, locale="id")
    assert "- Alamat:" in id_ and "- Jam buka: sepuluh pagi" in id_
    assert "- Address:" not in id_


def test_info_inti_follows_the_kb_identity_language():
    """The tenant language written by kb_render drives the default labels."""
    import yaml

    from src.prompts import knowledge
    from src.prompts.kb_render import render_knowledge_yaml

    def render(language: str | None) -> str:
        kwargs = {} if language is None else {"language": language}
        text = render_knowledge_yaml(
            tenant="acme", vertical="restaurant", agent_name="Sari",
            verbosity="seimbang", kb_basic={"business_hours": "10.00-22.00"}, **kwargs,
        )
        return knowledge.render_info_inti(yaml.safe_load(text))

    assert "- Address: Indonesia" in render(None)
    assert "- Address: Indonesia" in render("en")
    assert "- Alamat: Indonesia" in render("id")


# ------------------------------------------------- Indonesian literal guard ---

@pytest.fixture
def frozen_prompt_clock(monkeypatch):
    """Freeze the seams the prompt uses to read the clock.

    ``contoh_dialog`` and the greeting pick a salutation from the current hour,
    and the after-hours section depends on the business hours vs "now". Both
    change how many Indonesian literals a rendered prompt contains, which used
    to make the count guard fail depending on the time of day.
    """
    from datetime import datetime, timedelta, timezone

    fixed = datetime(2026, 6, 1, 10, 0, tzinfo=timezone(timedelta(hours=8)))
    monkeypatch.setenv("NFX_NOW_ISO", fixed.isoformat())
    from src.prompts.blocks import greeting as G

    monkeypatch.setattr(G, "_greeting_now", lambda tz=None: fixed.astimezone(tz) if tz else fixed)
    return fixed


def test_indonesian_literals_do_not_regress(example_kb, frozen_prompt_clock):
    """Rendered Indonesian text volume is pinned; deleting a rule fails this."""
    template_text = []
    for register in T.ADDRESS_REGISTERS:
        template_text += [
            T.bicara_rules(register, locale="id"),
            T.situasi_rules(register, locale="id"),
            T.konfirmasi_rules(register, locale="id"),
            T.konfirmasi_rules(register, mode="s2s", locale="id"),
            T.situasi_mini_s2s(register, locale="id"),
            T.panduan_suara_s2s(register, locale="id"),
            T.personality_block("ramah", register, locale="id"),
        ]
    template_text += [
        T.persona_template("id"),
        T.staff_persona_s2s("id"),
        T.markup_rules("id"),
        T.angka_rules("id"),
        T.contoh_dialog("id"),
        T.bahasa_rules(locale="id"),
        T.bahasa_rules(mode="s2s", locale="id"),
        T.aturan_tool_s2s("id"),
        T.contoh_dialog_s2s("id"),
        T.angka_rules_s2s("id"),
    ]
    for tone in T.PERSONALITY_BLOCKS:
        template_text.append(T.personality_block(tone, "kak", locale="id"))
    assert sum(_id_hits(t) for t in template_text) >= 1479

    tenant_text = [
        TP.build_tenant_system_prompt(_tenant_cfg(), "Villa Demo", locale="id"),
        TP.build_tenant_system_prompt(_tenant_cfg(), "Villa Demo", mode="s2s", locale="id"),
        TP.build_tenant_system_prompt({"address_register": "kak"}, "Villa Demo", locale="id"),
        TP.default_greeting("Villa Demo", "Rina", "kak", locale="id"),
    ]
    # Volume guard, not a byte lock: the rendered tenant prompt picks a salutation
    # from the current hour (pagi/siang/sore/malam), which moves this count by a
    # couple of literals depending on when the suite runs. The byte-level lock for
    # these prompts is the golden matrix in tests/test_prompt_golden.py; this number
    # only has to catch a deleted rule.
    assert sum(_id_hits(t) for t in tenant_text) >= 785

    phrases_text = [P.phrase(k, "id") for k in P.PHRASES]
    for register in T.ADDRESS_REGISTERS:
        phrases_text += list(P.idle_pool("id", register)) + list(P.ack_pool("id", register))
    assert sum(_id_hits(t) for t in phrases_text) >= 50
