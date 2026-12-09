"""Greeting: spoke business names, salutations and greeting variants.

Produces the spoken-safe business name (legal prefixes/domains stripped), the
``{agent_name}`` substitution, time-of-day salutations and all greeting
variants. Inputs that change output: the stored greeting, agent/business name,
address register, locale and the clock (``_greeting_now`` is the test seam).
"""

from __future__ import annotations

import os
import re
import sys

from src.prompts.locales import normalize_locale

AGENT_NAME_TOKEN = "{agent_name}"

_AGENT_NAME_SEP = re.compile(r"\s*[—–]\s*|\s+-\s+")
_BUSINESS_PREFIX_RE = re.compile(r"^(?:PT|CV|UD|PD)\.?\s+", re.IGNORECASE)
_BUSINESS_GELAR_RE = re.compile(r",\s*(?:[A-Z]\w*\.)+\s*\.?\s*$")
_BUSINESS_DOMAIN_RE = re.compile(r"\.(?:co\.id|id|com|net|org)\.?$", re.IGNORECASE)
_BUSINESS_VILLA_RE = re.compile(r"\b([Vv])illa(s?)\b")


def business_name_for_speech(name: str) -> str:
    """Business name that reads well aloud (strips legal prefixes and domains)."""
    if not isinstance(name, str):
        return ""
    out = name.strip()
    if not out:
        return ""
    out = _BUSINESS_PREFIX_RE.sub("", out)
    out = _BUSINESS_GELAR_RE.sub("", out)
    out = _BUSINESS_DOMAIN_RE.sub("", out)
    out = _AGENT_NAME_SEP.sub(" ", out)
    out = _BUSINESS_VILLA_RE.sub(lambda m: ("Vila" if m.group(1) == "V" else "vila") + m.group(2), out)
    return re.sub(r"\s+", " ", out).strip().rstrip(".")


def apply_agent_name(text, agent_name: str):
    """Fill ``{agent_name}`` via ``str.replace`` (never ``.format``).

    Admin-authored prompts may contain other braces (JSON, tool placeholders);
    ``.format`` would raise on them and break the call. An empty name falls back
    to the voice-aligned default so the token never leaks raw into speech.
    """
    if not isinstance(text, str) or not text:
        return text
    nama = str(agent_name or "").strip()
    if not nama:
        from src.prompts.blocks.persona import voice_agent_name

        nama = voice_agent_name()
    return text.replace(AGENT_NAME_TOKEN, nama)

# Batas salam waktu (jam lokal AGENT_TZ): 04–10 pagi, 11–14 siang, 15–17 sore,
# 18–03 malam — konvensi telepon Indonesia. English has three bands (morning,
# afternoon, evening); "sore" (15–17) folds into "Good afternoon".
_SALAM_BANDS: dict[str, tuple[tuple[int, str], ...]] = {
    "id": (
        (4, "Selamat pagi"),
        (11, "Selamat siang"),
        (15, "Selamat sore"),
        (18, "Selamat malam"),
    ),
    "en": (
        (4, "Good morning"),
        (11, "Good afternoon"),
        (17, "Good evening"),
    ),
}

# Bait register: `kak`/`bapak_ibu` menyapa; `profesional`/`netral` tanpa kata
# panggilan (kalimat tetap utuh) — bukan "Kak" untuk semua orang.
_REGISTER_BAIT: dict[str, dict[str, str]] = {
    "kak": {
        "id": "Ada yang bisa dibantu, Kak?",
        "en": "How can I help you?",
    },
    "bapak_ibu": {
        "id": "Ada yang bisa dibantu, Bapak/Ibu?",
        "en": "How can I help you, Sir/Ma'am?",
    },
    "profesional": {
        "id": "Ada yang bisa dibantu?",
        "en": "How can I help you?",
    },
    "netral": {
        "id": "Ada yang bisa dibantu?",
        "en": "How can I help you?",
    },
}

_HELLO = {"id": "Halo", "en": "Hello"}
_WITH_NAME = {"id": "dengan", "en": "this is"}
_FROM = {"id": "dari", "en": "from"}

def _loc(locale: str | None) -> str:
    """Unknown/None locale → ``en`` (English is the default prompt language)."""
    return normalize_locale(locale)


def _greeting_now(tz):
    """Seam testability salam waktu — test monkeypatch ini, bukan jam sistem."""
    from datetime import datetime

    return datetime.now(tz)

def time_salutation(now, locale: str = "en") -> str:
    """Salam waktu dari jam lokal: pagi/siang/sore/malam (en: morning/afternoon/evening)."""
    loc = _loc(locale)
    jam = now.hour
    label = "Selamat malam" if loc == "id" else "Good evening"  # 18:00–03:59
    for start, text in _SALAM_BANDS[loc]:
        if jam >= start:
            label = text
    return label


def default_greeting(
    business_name: str, agent_name: str, register: str = "profesional",
    locale: str | None = None,
) -> str:
    """Template sapaan default: "Halo, {salam}, dengan {nama} dari {bisnis}. …?"

    Nama-dulu gaya resepsionis (G-01); nama bisnis selalu lewat sanitizer
    `business_name_for_speech` (G-03) supaya "strip"/PT/.id tak ikut terucap.
    Salam waktu mengikuti `AGENT_TZ`; bait mengikuti register
    `identity.address_register` (kak/bapak_ibu/profesional/netral).

    English is the default when ``locale`` is not given; the caller that has a
    tenant config or KB should pass the tenant language (see
    :func:`greeting_locale`). The Indonesian template stays behind ``"id"``.
    """
    from zoneinfo import ZoneInfo

    from src.prompts.blocks.persona import agent_name_for_voice
    loc = _loc(locale)
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    salam = time_salutation(_greeting_now(tz), loc).lower()
    bait = _REGISTER_BAIT.get(_address_reg_or_default(register), _REGISTER_BAIT["profesional"])[loc]
    mentah_bisnis = str(business_name or "").strip()
    bisnis = business_name_for_speech(business_name)
    # Nama ucap dinormalkan di sini juga (kosong/Asisten/==bisnis mentah →
    # nama suara) supaya pemanggil langsung tak pernah hasilkan "dengan .".
    nama = agent_name_for_voice(agent_name, mentah_bisnis)
    if not bisnis:
        return f"{_HELLO[loc]}, {salam}, {_WITH_NAME[loc]} {nama}. {bait}"
    if nama.casefold() == bisnis.casefold():
        return f"{_HELLO[loc]}, {salam}, {_FROM[loc]} {bisnis}. {bait}"
    return f"{_HELLO[loc]}, {salam}, {_WITH_NAME[loc]} {nama} {_FROM[loc]} {bisnis}. {bait}"

def _address_reg_or_default(register: str | None) -> str:
    return register if register in _REGISTER_BAIT else "profesional"


def greeting_locale(agent_config: dict | None = None, locale: str | None = None) -> str:
    """Language for the greeting: explicit ``locale`` wins, else the tenant's.

    ``agent_config.language`` is the tenant-configured field (the same value
    ``TenantProfile.language`` exposes) and is written into the KB by
    ``kb_render``. A tenant without a language (or ``"auto"``) gets English.
    """
    if locale is not None:
        return _loc(locale)
    cfg = agent_config if isinstance(agent_config, dict) else {}
    return _loc(cfg.get("language"))


def greeting_variants_for_identity(
    business_name: str | None,
    agent_name: str | None,
    register: str | None,
    explicit: str | None = None,
    locale: str | None = None,
) -> list[str]:
    """Teks greeting yang mungkin diucapkan sepanjang hari (§6.5).

    Sapaan tenant yang DIISI (`identity.greeting`) dihormati apa adanya → satu
    varian. Tanpa sapaan tersimpan → empat varian salam waktu dari template
    default yang sama (pagi/siang/sore/malam); pra-render semuanya SEKALI
    supaya greeting cache-hit kapan pun panggilan masuk.
    """
    loc = _loc(locale)
    g = str(explicit or "").strip()
    if g:
        return [g]
    from src.prompts.blocks.persona import agent_name_for_voice
    nama = agent_name_for_voice(agent_name, business_name)
    bisnis = business_name_for_speech(business_name) or nama
    bait = _REGISTER_BAIT[_address_reg_or_default(register)][loc]
    out: list[str] = []
    for _start, salam in _SALAM_BANDS[loc]:
        kecil = salam.lower()
        if not nama or nama.casefold() == bisnis.casefold():
            out.append(f"{_HELLO[loc]}, {kecil}, {_FROM[loc]} {bisnis}. {bait}")
        else:
            out.append(f"{_HELLO[loc]}, {kecil}, {_WITH_NAME[loc]} {nama} {_FROM[loc]} {bisnis}. {bait}")
    return out


def greeting_variants_for_tenant(
    agent_config: dict | None = None, locale: str | None = None,
) -> list[str]:
    """Varian greeting dari agent_config tenant (jalur host/main).

    The tenant's configured language decides by default; an explicit ``locale``
    still wins. A tenant without a language gets the English greeting.
    """
    cfg = agent_config if isinstance(agent_config, dict) else {}
    return greeting_variants_for_identity(
        cfg.get("business_name") or cfg.get("tenant_name") or cfg.get("name"),
        cfg.get("agent_name"),
        cfg.get("address_register"),
        cfg.get("greeting"),
        locale=greeting_locale(cfg, locale),
    )


def greeting_variants_from_kb_identity(locale: str | None = None) -> list[str]:
    """Varian greeting dari KB container (jalur pipeline/harness) — cermin
    `greeting_from_kb_identity`, tapi mengembalikan semua varian salam waktu.

    ``identity.language`` (written from the tenant config by ``kb_render``)
    decides by default; an explicit ``locale`` still wins.
    """
    try:
        from src.prompts.knowledge import identity

        ident = identity() or {}
        business_name = str(ident.get("name") or "").strip()
        raw_name = str(ident.get("agent_name") or "").strip()
        if not business_name and not raw_name:
            return []
        register = ident.get("address_register") or ident.get("address") or "profesional"
        if register not in _REGISTER_BAIT:
            register = "profesional"
        return greeting_variants_for_identity(
            business_name or raw_name, raw_name or business_name, str(register),
            str(ident.get("greeting") or "").strip() or None,
            locale=greeting_locale(ident, locale),
        )
    except Exception:
        return []

def resolve_agent_name(agent_config: dict, persona_name: str | None = None) -> str:
    """Nama yang disebut agen: persona menang, lalu agent_config, lalu "Asisten".

    Persona menentukan SUARA, jadi ia juga menentukan nama — suara perempuan
    yang memperkenalkan diri sebagai "Bagas" adalah cacat yang pernah lolos ke
    produksi. `agent_config.agent_name` dipertahankan sebagai fallback karena
    onboarding lama mengisinya (dengan nama bisnis) dan tenant tanpa persona
    tidak boleh berubah perilakunya.

    HUM-06: nama hasil fungsi ini masih boleh "Asisten"/nama bisnis — pemanggil
    yang MENGUCAPKANnya (greeting, prompt S2S) menormalkan lewat
    `agent_name_for_voice` supaya cocok dengan suara yang terdengar.
    """
    cfg = agent_config if isinstance(agent_config, dict) else {}
    return (
        str(persona_name or "").strip()
        or str(cfg.get("agent_name") or "").strip()
        or "Asisten"
    )


def build_tenant_greeting(
    agent_config: dict, tenant_name: str, persona_name: str | None = None,
    locale: str | None = None,
) -> str:
    """Sapaan audio tenant: agent_config.greeting apa adanya, else turunan identitas.

    HUM-06 (§6.4): tanpa greeting tersimpan → template CS telepon + salam waktu
    `AGENT_TZ` + bait register, dan nama ucap = nama yang cocok suara
    (`agent_name_for_voice`: nama bisnis/"Asisten"/kosong → OMNI_AGENT_NAME,
    default Rizky).

    English-first: without an explicit ``locale`` the tenant's configured
    language (``agent_config.language`` — the same value
    ``TenantProfile.language`` exposes) decides. A tenant without a language
    gets English; one configured ``id`` gets the Indonesian greeting. A stored
    ``greeting`` is owner content and is used verbatim in either language.
    """
    from src.prompts.blocks.persona import agent_name_for_voice
    cfg = agent_config if isinstance(agent_config, dict) else {}
    business_name = str(tenant_name or "").strip()
    # Nama ucap = nama yang cocok suara (persona dihormati bila ada namanya).
    agent_name = agent_name_for_voice(resolve_agent_name(cfg, persona_name), business_name)
    g = str(cfg.get("greeting") or "").strip()
    if g:
        # Greeting tersimpan dipakai apa adanya (kontrak GT-1) — hanya token
        # {agent_name} yang diisi, supaya tenant bisa ikut nama persona tanpa
        # kehilangan kalimatnya sendiri.
        return apply_agent_name(g, agent_name)
    register = cfg.get("address_register") or "profesional"  # FX-05: default owner 29 Sep
    return default_greeting(
        business_name or agent_name, agent_name, str(register),
        locale=greeting_locale(cfg, locale),
    )


def greeting_from_kb_identity(locale: str | None = None) -> str | None:
    """Sapaan audio dari KB container (identity.greeting / agent_name+name).

    Jalur container tidak punya agent_config — KB yang di-seed provision adalah
    cerminnya. Return None bila KB tak terjangkau → pemanggil jatuh ke jalur lama
    (WAV cache / pool) daripada gagal start.

    HUM-06 (§6.4): tanpa `identity.greeting` → template CS telepon + salam waktu
    + bait register; nama ucap lewat `agent_name_for_voice` (nama bisnis tidak
    pernah diucapkan sebagai nama orang).

    English-first: ``identity.language`` (the tenant language written by
    ``kb_render``) decides by default; an explicit ``locale`` still wins and a
    KB without a language gets English.
    """
    try:
        from src.prompts.knowledge import identity

        from src.prompts.blocks.persona import agent_name_for_voice
        ident = identity() or {}
        business_name = str(ident.get("name") or "").strip()
        raw_name = str(ident.get("agent_name") or "").strip()
        if not business_name and not raw_name:
            # KB kosong / tak berisi identitas → perilaku lama: None (pemanggil
            # jatuh ke WAV cache / pool) — bukan sapaan tanpa nama bisnis.
            return None
        agent_name = agent_name_for_voice(raw_name, business_name)
        g = str(ident.get("greeting") or "").strip()
        if g:
            # Token diisi dari
            # identitas KB supaya `{agent_name}` tidak pernah ikut TERUCAP.
            return apply_agent_name(g, agent_name)
        if agent_name or business_name:
            register = ident.get("address_register") or ident.get("address") or "profesional"
            if register not in _REGISTER_BAIT:
                register = "profesional"
            return default_greeting(
                business_name or agent_name, agent_name or business_name, str(register),
                locale=greeting_locale(ident, locale),
            )
    except Exception as e:
        print(f"[tenant_prompt] greeting KB gagal (fail-open): {e}", file=sys.stderr)
    return None


# Prefix for a stored tenant greeting in the legacy prompt variant.
GREETING_HEAD: dict[str, str] = {
    "en": "Greet the caller at the start with:",
    "id": "Sapa penelepon di awal dengan:",
}

# Whole SAPAAN line for the S2S variant: the pipeline already spoke the greeting.
S2S_GREETING_LINE: dict[str, str] = {
    "en": "## SAPAAN\n- The opening greeting has already been said — do not repeat it.",
    "id": "## SAPAAN\n- Sapaan pembuka sudah diucapkan — jangan diulang.",
}
