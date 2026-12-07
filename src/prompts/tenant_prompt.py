"""System prompt agent tenant, identitas dari tenants.agent_config, bukan KB global.

Agent user utuh: persona dari agent_config (agent_name, address, personality,
kb_basic) + aturan bicara generik. Konten KB global (Novi/Voice Now,
offerings/policies/faq) TIDAK dirender; fakta bisnis wajib diretrieval via
tool search_business_info yang sudah ter-scope per tenant (tenant_id_var).
"""
from __future__ import annotations

import os
import re
import sys

from src.prompts.templates import (
    ANGKA_RULES,
    MARKUP_RULES,
    PERSONALITY_BLOCKS,
    PERSONA_TEMPLATE,
    bahasa_rules,
    bicara_rules,
    konfirmasi_rules,
    personality_block,
    situasi_rules,
)

# Dulu baris pertama berbunyi "Kamu TIDAK diberi ... jam buka ... di prompt ini"
# tepat setelah INFO_DASAR_BISNIS yang MEMUAT jam buka — instruksi bertentangan.
# HUM-04 (K9): perjelas bahwa info yang SUDAH ada di prompt (INFO_DASAR_BISNIS)
# dijawab langsung tanpa tool — dulu model terdorong memanggil search untuk
# alamat/jam yang sudah tertera, dan pencarian itu mengembalikan chunk lain.
_RETRIEVAL_RULES = """\
## SUMBER_INFORMASI_BISNIS
- Info di INFO_DASAR_BISNIS (bila ada) boleh langsung dipakai untuk menjawab —
  alamat/lokasi, jam buka, parkir, layanan/produk utama, dan hal yang sudah
  tertulis di prompt ini TIDAK perlu dicari lewat tool.
- Untuk detail lain yang TIDAK ada di prompt (harga, menu, jadwal, kebijakan,
  FAQ), panggil dulu tool search_business_info(query=...) dan jawab HANYA dari
  hasilnya.
- Jangan pernah mengarang harga, jadwal, atau kebijakan. Bila tool tidak
  mengembalikan hasil yang relevan, katakan jujur bahwa informasi itu belum
  ada di sistem, lalu tawarkan meneruskan ke staf (escalate). DILARANG
  menyebut item, harga, atau kebijakan dari pengetahuan umum — jawaban yang
  tidak bersumber dari INFO_DASAR_BISNIS atau hasil tool adalah karangan."""


_COLLECT_LABELS = (("name", "nama"), ("phone", "nomor telepon"), ("pax", "jumlah orang (pax)"))


# ---------------------------------------------------------------------------
# Speech-safe text helpers (neutral: no persona catalogue dependency)
# ---------------------------------------------------------------------------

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
        from src.prompts.templates import voice_agent_name

        nama = voice_agent_name()
    return text.replace(AGENT_NAME_TOKEN, nama)


# ---------------------------------------------------------------------------
# HUM-06 (§6.4) — sapaan default gaya CS telepon + salam waktu (`AGENT_TZ`)
# + bait register. Sapaan yang DIISI tenant tetap dihormati apa adanya (GT-1);
# fungsi ini hanya template default yang dulu "Halo Kak, terima kasih sudah
# menghubungi …" (§5.3: "Kak" melanggar register `profesional`).
# ---------------------------------------------------------------------------

# Batas salam waktu (jam lokal AGENT_TZ): 04–10 pagi, 11–14 siang, 15–17 sore,
# 18–03 malam — konvensi telepon Indonesia.
_SALAM_BANDS: tuple[tuple[int, str], ...] = (
    (4, "Selamat pagi"),
    (11, "Selamat siang"),
    (15, "Selamat sore"),
    (18, "Selamat malam"),
)

# Bait register: `kak`/`bapak_ibu` menyapa; `profesional`/`netral` tanpa kata
# panggilan (kalimat tetap utuh) — bukan "Kak" untuk semua orang.
_REGISTER_BAIT: dict[str, str] = {
    "kak": "Ada yang bisa dibantu, Kak?",
    "bapak_ibu": "Ada yang bisa dibantu, Bapak/Ibu?",
    "profesional": "Ada yang bisa dibantu?",
    "netral": "Ada yang bisa dibantu?",
}


def _greeting_now(tz):
    """Seam testability salam waktu — test monkeypatch ini, bukan jam sistem."""
    from datetime import datetime

    return datetime.now(tz)


def time_salutation(now) -> str:
    """Salam waktu dari jam lokal: pagi/siang/sore/malam."""
    jam = now.hour
    label = "Selamat malam"  # 18:00–03:59
    for start, text in _SALAM_BANDS:
        if jam >= start:
            label = text
    return label


def default_greeting(
    business_name: str, agent_name: str, register: str = "profesional"
) -> str:
    """Template sapaan default: "Halo, {salam}, dengan {nama} dari {bisnis}. …?"

    Nama-dulu gaya resepsionis (G-01); nama bisnis selalu lewat sanitizer
    `business_name_for_speech` (G-03) supaya "strip"/PT/.id tak ikut terucap.
    Salam waktu mengikuti `AGENT_TZ`; bait mengikuti register
    `identity.address_register` (kak/bapak_ibu/profesional/netral).
    """
    from zoneinfo import ZoneInfo

    from src.prompts.templates import agent_name_for_voice
    tz = ZoneInfo(os.environ.get("AGENT_TZ", "Asia/Makassar"))
    salam = time_salutation(_greeting_now(tz)).lower()
    bait = _REGISTER_BAIT.get(_address_reg_or_default(register), _REGISTER_BAIT["profesional"])
    mentah_bisnis = str(business_name or "").strip()
    bisnis = business_name_for_speech(business_name)
    # Nama ucap dinormalkan di sini juga (kosong/Asisten/==bisnis mentah →
    # nama suara) supaya pemanggil langsung tak pernah hasilkan "dengan .".
    nama = agent_name_for_voice(agent_name, mentah_bisnis)
    if not bisnis:
        return f"Halo, {salam}, dengan {nama}. {bait}"
    if nama.casefold() == bisnis.casefold():
        return f"Halo, {salam}, dari {bisnis}. {bait}"
    return f"Halo, {salam}, dengan {nama} dari {bisnis}. {bait}"


def _address_reg_or_default(register: str | None) -> str:
    return register if register in _REGISTER_BAIT else "profesional"


def greeting_variants_for_identity(
    business_name: str | None,
    agent_name: str | None,
    register: str | None,
    explicit: str | None = None,
) -> list[str]:
    """Teks greeting yang mungkin diucapkan sepanjang hari (§6.5).

    Sapaan tenant yang DIISI (`identity.greeting`) dihormati apa adanya → satu
    varian. Tanpa sapaan tersimpan → empat varian salam waktu dari template
    default yang sama (pagi/siang/sore/malam); pra-render semuanya SEKALI
    supaya greeting cache-hit kapan pun panggilan masuk.
    """
    g = str(explicit or "").strip()
    if g:
        return [g]
    from src.prompts.templates import agent_name_for_voice
    nama = agent_name_for_voice(agent_name, business_name)
    bisnis = business_name_for_speech(business_name) or nama
    bait = _REGISTER_BAIT[_address_reg_or_default(register)]
    out: list[str] = []
    for _start, salam in _SALAM_BANDS:
        kecil = salam.lower()
        if not nama or nama.casefold() == bisnis.casefold():
            out.append(f"Halo, {kecil}, dari {bisnis}. {bait}")
        else:
            out.append(f"Halo, {kecil}, dengan {nama} dari {bisnis}. {bait}")
    return out


def greeting_variants_for_tenant(agent_config: dict | None = None) -> list[str]:
    """Varian greeting dari agent_config tenant (jalur host/main)."""
    cfg = agent_config if isinstance(agent_config, dict) else {}
    return greeting_variants_for_identity(
        cfg.get("business_name") or cfg.get("tenant_name") or cfg.get("name"),
        cfg.get("agent_name"),
        cfg.get("address_register"),
        cfg.get("greeting"),
    )


def greeting_variants_from_kb_identity() -> list[str]:
    """Varian greeting dari KB container (jalur pipeline/harness) — cermin
    `greeting_from_kb_identity`, tapi mengembalikan semua varian salam waktu."""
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
    agent_config: dict, tenant_name: str, persona_name: str | None = None
) -> str:
    """Sapaan audio tenant: agent_config.greeting apa adanya, else turunan identitas.

    HUM-06 (§6.4): tanpa greeting tersimpan → template CS telepon + salam waktu
    `AGENT_TZ` + bait register, dan nama ucap = nama yang cocok suara
    (`agent_name_for_voice`: nama bisnis/"Asisten"/kosong → OMNI_AGENT_NAME,
    default Rizky).
    """
    from src.prompts.templates import agent_name_for_voice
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
    return default_greeting(business_name or agent_name, agent_name, str(register))


def greeting_from_kb_identity() -> str | None:
    """Sapaan audio dari KB container (identity.greeting / agent_name+name).

    Jalur container tidak punya agent_config — KB yang di-seed provision adalah
    cerminnya. Return None bila KB tak terjangkau → pemanggil jatuh ke jalur lama
    (WAV cache / pool) daripada gagal start.

    HUM-06 (§6.4): tanpa `identity.greeting` → template CS telepon + salam waktu
    + bait register; nama ucap lewat `agent_name_for_voice` (nama bisnis tidak
    pernah diucapkan sebagai nama orang).
    """
    try:
        from src.prompts.knowledge import identity

        from src.prompts.templates import agent_name_for_voice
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
                business_name or agent_name, agent_name or business_name, str(register)
            )
    except Exception as e:
        print(f"[tenant_prompt] greeting KB gagal (fail-open): {e}", file=sys.stderr)
    return None

_UNSURE_LINES = {
    # LF-093: live transfer does not exist — offer a call-back from the team instead.
    "escalate": "- Kalau tidak yakin dengan jawaban: tawarkan agar tim menghubungi kembali (escalate), jangan mengarang.",
    "reask": "- Kalau tidak yakin dengan jawaban: tanyakan ulang dengan satu kalimat singkat, jangan menebak.",
}

_HUMAN_REQUEST_LINES = {
    # NR-16: sambung langsung ke staf belum ada — "transfer" dulu membuat agen menjanjikan
    # sambungan yang tak pernah terjadi; keduanya kini = catat (escalate) + staf menghubungi.
    "transfer": "- Kalau penelepon minta bicara dengan staf/manusia: catat lewat escalate, sampaikan staf akan menghubungi kembali (tidak bisa disambungkan langsung).",
    "callback": "- Kalau penelepon minta bicara dengan staf/manusia: catat lewat escalate, sampaikan staf akan menghubungi kembali.",
}

_AFTER_HOURS_LINES = {
    "answer_note": "- Di luar jam operasional: tetap jawab singkat lalu catat pesannya sebagai note (buat ticket note).",
    "info_only": "- Di luar jam operasional: sampaikan jam operasional saja, jangan buat booking.",
}

# INT-10: workflow deklaratif (docs/17 §5.4) → instruksi prompt (docs/17 §6).
# Hanya dirender bila workflow_config diberikan; tanpanya output identik INT-09.
_WORKFLOW_INTENT_LINES = {
    "faq": (
        "## BATAS_INTENT_FAQ",
        "- Pertanyaan FAQ/info bisnis (layanan, harga, jadwal, kebijakan) TIDAK dilayani lewat telepon ini.\n"
        "- Arahkan penelepon ke staf untuk info tersebut; JANGAN panggil tool search_business_info.",
    ),
    "reservation": (
        "## BATAS_INTENT_RESERVASI",
        "- Reservasi/pemesanan TIDAK dilayani lewat telepon ini.\n"
        "- Arahkan penelepon ke staf; JANGAN panggil tool create_ticket.",
    ),
    "escalation": (
        "## BATAS_INTENT_ESKALASI",
        "- Sambungan ke staf TIDAK tersedia lewat telepon ini.\n"
        "- Catat nomor penelepon dan janjikan staf menelepon balik; JANGAN panggil tool escalate.",
    ),
}


_WORKFLOW_FALLBACK_LINE = (
    "## FALLBACK",
    "- Bila tidak yakin dengan jawaban atau tool gagal: tawarkan bantuan staf lalu panggil escalate, jangan mengarang.",
)


def tenant_has_flow(agent_config: dict | None) -> bool:
    """True bila tenant sudah punya Alur agen yang disimpan (bukan hasil konversi).

    D-19 §4: satu sumber. Untuk tenant beralur, section bentuk lama TIDAK dirender
    supaya agen tidak menerima dua instruksi yang saling bertentangan. Tenant tanpa
    alur tetap mendapat perilaku lama (byte-identik).
    """
    cfg = agent_config if isinstance(agent_config, dict) else {}
    flow = cfg.get("flow")
    return isinstance(flow, dict) and bool(flow.get("needs"))


def _render_workflow_sections(workflow_config: dict | None) -> list[str]:
    """Render workflow_config deklaratif jadi section prompt. [] bila kosong."""
    if not isinstance(workflow_config, dict) or not workflow_config:
        return []
    sections: list[str] = []
    intents = workflow_config.get("intents")
    if isinstance(intents, dict):
        for intent, (heading, body) in _WORKFLOW_INTENT_LINES.items():
            if intents.get(intent) is False:
                sections.append(f"{heading}\n{body}")
    # NR-16: auto_routing (konfirmasi ulang vs langsung) tak dirender lagi — permintaan
    # selalu dicatat apa adanya tanpa konfirmasi ulang (owner 7 Okt).
    fallback = workflow_config.get("fallback")
    if isinstance(fallback, str) and fallback.strip().lower() == "offer_staff":
        sections.append(f"{_WORKFLOW_FALLBACK_LINE[0]}\n{_WORKFLOW_FALLBACK_LINE[1]}")
    closing = workflow_config.get("closing")
    if isinstance(closing, str) and closing.strip():
        sections.append(f'## PENUTUP\n- Tutup panggilan dengan: "{closing.strip()}"')
    return sections


def _vertical_label(vertical: str | None) -> str:
    """Label jenis bisnis untuk instruksi agen (katalog bersama)."""
    if not vertical:
        return "bisnis"
    try:
        from src.flow.schema import CATALOG

        for entry in CATALOG["verticals"]:
            if entry["id"] == vertical:
                return str(entry["label"]).lower()
    except Exception:
        return "bisnis"
    return str(vertical)


def _render_flow_sections(
    cfg: dict,
    workflow_config: dict | None,
    *,
    vertical: str | None,
    agent_name: str,
    tenant_name: str = "",
) -> list[str]:
    """Section Alur agen (D-19). [] bila tenant belum punya alur.

    Sumber: `agent_config.flow` (draf/terbit sudah dipisah pemanggil) lalu
    migrasi bentuk lama. Kegagalan renderer tidak boleh mematikan prompt:
    agen tetap bicara dengan konfigurasi lama, dan kegagalannya tercatat di
    provenance supaya terlihat saat diagnosis.
    """
    try:
        from src.flow.render import flow_prompt_sections

        return flow_prompt_sections(
            cfg,
            workflow_config,
            tenant={
                # Nama bisnis dari sumber yang sama dengan pratinjau dan sapaan:
                # baris tenant (diteruskan pemanggil), lalu nama di agent_config.
                "name": tenant_name or cfg.get("business_name") or cfg.get("tenant_name") or "",
                "greeting": cfg.get("greeting"),
            },
            persona_name=agent_name,
            vertical_label=_vertical_label(vertical),
        )
    except Exception:
        from src import prompt_provenance as _pp

        _pp.record("ALUR_AGEN", "fallback", "render_gagal")
        return []




def build_tenant_system_prompt(
    agent_config: dict,
    tenant_name: str,
    workflow_config: dict | None = None,
    vertical: str | None = None,
    persona_name: str | None = None,
    mode: str = "legacy",
    call_id: str | None = None,
) -> str:
    """Prompt tenant dari agent_config (jalur preview/test-call in-process).

    HUM-04: `mode="s2s"` memakai varian S2S untuk section yang berbeda per
    varian (ATURAN_BICARA tanpa aturan TTS, BAHASA mengikuti bahasa penelepon
    per giliran). `mode="legacy"` (default) byte-identik dengan perilaku lama.
    """
    cfg = agent_config if isinstance(agent_config, dict) else {}
    agent_name = resolve_agent_name(cfg, persona_name)
    business_name = str(tenant_name or "").strip() or agent_name
    location = str(cfg.get("address") or "").strip() or "bisnis kami"
    from src import prompt_provenance as _pp

    _pp.start(mode, "tenant")  # B3: provenance render prompt tenant

    # BT-04: persona per vertical dari profil (asisten restoran / klinik /
    # penjadwalan...) + section TUJUAN_PANGGILAN + SLOT_WAJIB. Vertical tidak
    # dikenal / kosong → PERSONA_TEMPLATE generik, tanpa kedua section —
    # byte-identik dengan perilaku pra-BT.
    # HUM-05: playbook vertikal ikut membawa contoh dialog (prompt_layer.exemplars
    # — sumber yang sama dengan KB container) supaya preview/test-call tidak
    # kehilangan contoh yang dipakai panggilan WA.
    persona_tmpl = PERSONA_TEMPLATE
    goal: dict = {}
    exemplars: dict | None = None
    if vertical:
        try:
            from src.booking import load_profile

            prof = load_profile(vertical)
            if not prof:
                # B3: profil tidak ditemukan → fallback terstruktur untuk diagnosis.
                from src import prompt_provenance as _pp

                _pp.record("PROFIL", "fallback", "profil_tidak_ditemukan")
                prof = {}
            _pl = prof.get("prompt_layer") or {}
            _tmpl = _pl.get("persona_template")
            if isinstance(_tmpl, str) and _tmpl.strip():
                persona_tmpl = _tmpl
            goal = prof.get("call_goal") if isinstance(prof.get("call_goal"), dict) else {}
            _ex = _pl.get("exemplars")
            if isinstance(_ex, dict):
                exemplars = {
                    k: v for k, v in _ex.items()
                    if k in ("id", "en") and isinstance(v, str) and v.strip()
                } or None
        except Exception:
            persona_tmpl = PERSONA_TEMPLATE
            goal = {}
            exemplars = None
            from src import prompt_provenance as _pp

            _pp.record("PROFIL", "fallback", "profil_tidak_tersedia")
    # KB-02: exemplars milik tenant (agent_config) MENANG atas contoh profil —
    # presedensi sama dengan render KB di provision.
    _own_ex = cfg.get("exemplars")
    if isinstance(_own_ex, dict):
        _own = {
            k: v for k, v in _own_ex.items()
            if k in ("id", "en") and isinstance(v, str) and v.strip()
        }
        if _own:
            exemplars = _own

    if not str(cfg.get("address") or "").strip():
        # NR-08: tanpa alamat → hilangkan "di {location}" (dulu "asisten X di bisnis kami").
        persona_tmpl = persona_tmpl.replace(" di {location}", "")
    if mode == "s2s":
        # HUM-06 (§6.1/§6.4): bentuk STAF + nama selaras suara; blok personality
        # (nada + aturan tanda baca TTS) tidak dirender — panduan suara yang
        # mengaturnya di varian S2S (ATURAN_BICARA mode-aware di bawah).
        from src.prompts.sections import agent_name_s2s
        from src.prompts.templates import STAFF_PERSONA_S2S

        agent_name = agent_name_s2s(agent_name, business_name)
        persona_tmpl = STAFF_PERSONA_S2S
        if not str(cfg.get("address") or "").strip():
            # NR-08 diparitas: tanpa alamat → tanpa " di bisnis kami".
            persona_tmpl = persona_tmpl.replace(" di {location}", "")
        persona = persona_tmpl.format(
            agent_name=agent_name, business_name=business_name, location=location
        )
    else:
        persona = persona_tmpl.format(
            agent_name=agent_name, business_name=business_name, location=location
        )
    # NR-08: register sapaan dari konfigurasi (dulu diabaikan → selalu "Kak").
    register = cfg.get("address_register") or "profesional"  # FX-05: default owner 29 Sep
    personality = cfg.get("personality")
    if mode != "s2s" and isinstance(personality, str) and personality in PERSONALITY_BLOCKS:
        persona += "\n" + personality_block(personality, register)

    extra_persona = cfg.get("persona")
    if isinstance(extra_persona, str) and extra_persona.strip():
        persona += f"\nKepribadian: {apply_agent_name(extra_persona.strip(), agent_name)}"

    from src.prompts.tts import tts_markup_allowed

    _markup = tts_markup_allowed() and mode != "s2s"
    parts = [
        f"## PERSONA\n{persona}",
        # VP-05: MARKUP_RULES di ekor ATURAN_BICARA — pola sama dengan
        # sections._render_bicara (VP-04) supaya container tenant juga dapat
        # panduan markup TTS (pause <#x#> maks SATU per giliran).
        # HUM-04: varian S2S tanpa aturan TTS/markup/tanda seru.
        "## ATURAN_BICARA\n" + bicara_rules(register, markup=_markup, mode=mode)
        + (f"\n{MARKUP_RULES}" if _markup else ""),
        f"## BAHASA\n{bahasa_rules(mode)}",
        f"## SITUASI\n{situasi_rules(register)}",
        f"## KONFIRMASI\n{konfirmasi_rules(register, mode=mode, call_id=call_id)}",
        f"## ANGKA\n{ANGKA_RULES}",
    ]

    # BT-04: output panggilan berbeda per tipe bisnis — tujuan + guardrails.
    if goal.get("output_id"):
        lines = [f"- {str(goal['output_id']).strip()}"]
        for r in goal.get("rules_id") or []:
            if isinstance(r, str) and r.strip():
                lines.append(f"- {r.strip()}")
        parts.append("## TUJUAN_PANGGILAN\n" + "\n".join(lines))

    # HUM-05: contoh dialog playbook vertikal (penanda fiktif + baris [tool: ...]
    # dirender oleh satu fungsi yang sama dengan jalur KB container).
    # B2/F4: budget & precedence dari komposer bersama — jalur tenant kini
    # setara dengan jalur container (contoh global S2S ikut bila muat).
    if exemplars:
        from src.prompts.composition import compose_contoh_dialog
        from src.prompts.sections import render_contoh_dialog
        from src.prompts.templates import CONTOH_DIALOG_S2S

        _contoh = render_contoh_dialog(exemplars, mode=mode)
        if _contoh:
            _text, _decisions = compose_contoh_dialog(
                _contoh, CONTOH_DIALOG_S2S if mode == "s2s" else None,
                global_mandatory=(mode == "s2s"),
            )
            if _text:
                from src import prompt_provenance as _pp

                _pp.record(
                    "CONTOH_DIALOG", "kb",
                    "; ".join(
                        f"{d['name']}={'ikut' if d['included'] else 'skip'}"
                        + (f" ({d['reason']})" if d.get("reason") else "")
                        for d in _decisions
                    ),
                )
                parts.append("## CONTOH_DIALOG\n" + _text)


    kb = cfg.get("kb_basic") if isinstance(cfg.get("kb_basic"), dict) else {}
    hours = str(kb.get("business_hours") or "").strip()
    services = str(kb.get("services") or "").strip()
    about = str(cfg.get("description") or "").strip()
    if hours or services or about:
        lines = ["## INFO_DASAR_BISNIS"]
        if about:
            lines.append(f"- Tentang bisnis: {about}")
        if hours:
            from src.prompts.hours import closed_days_note

            note = closed_days_note(hours)
            lines.append(f"- Jam buka: {hours}" + (f" ({note})" if note else ""))
        if services:
            lines.append(f"- Layanan/produk utama: {services}")
        parts.append("\n".join(lines))

    parts.append(_RETRIEVAL_RULES)

    rules = cfg.get("rules")
    if isinstance(rules, dict):
        collect = rules.get("collect")
        if isinstance(collect, dict):
            # NR-16: toggle "kumpulkan data" = sertakan BILA disebut, bukan interogasi
            # (owner 7 Okt). Nomor WA penelepon tercatat otomatis — tak perlu ditanya.
            wanted = [label for key, label in _COLLECT_LABELS if collect.get(key) is True and key != "phone"]
            if wanted:
                parts.append(
                    "## DATA_DICATAT\n- Saat mencatat permintaan, sertakan bila penelepon menyebutnya: "
                    + ", ".join(wanted)
                    + ". Jangan menanyakannya satu per satu; nomor penelepon tercatat otomatis."
                )
        eskalasi = []
        unsure = _UNSURE_LINES.get(rules.get("unsure") if isinstance(rules.get("unsure"), str) else "")
        if unsure:
            eskalasi.append(unsure)
        human = _HUMAN_REQUEST_LINES.get(
            rules.get("human_request") if isinstance(rules.get("human_request"), str) else ""
        )
        if human:
            eskalasi.append(human)
        if eskalasi:
            parts.append("## ATURAN_ESKALASI\n" + "\n".join(eskalasi))
        after = _AFTER_HOURS_LINES.get(
            rules.get("after_hours") if isinstance(rules.get("after_hours"), str) else ""
        )
        # NFX-11: evaluator jam-vs-waktu — closed + rules.after_hours → section
        # LUAR_JAM aktif walau tanpa trigger waktu sebelumnya; open/unknown →
        # perilaku lama (fail-open). now injeksibel via env NFX_NOW_ISO (test).
        if after:
            try:
                from src.prompts.hours import evaluate_hours

                _now_test = os.environ.get("NFX_NOW_ISO")
                _now_dt = None
                if _now_test:
                    from datetime import datetime as _dt

                    _now_dt = _dt.fromisoformat(_now_test)
                if evaluate_hours(hours, _now_dt) == "closed":
                    parts.append("## LUAR_JAM_OPERASIONAL\n" + after)
            except Exception:
                pass

    greeting = cfg.get("greeting")
    if isinstance(greeting, str) and greeting.strip():
        if mode == "s2s":
            # HUM-06 (§6.4): sapaan sudah diucapkan pipeline (greeting tenant
            # apa adanya) — prompt menyinkronkan supaya tidak diulang.
            parts.insert(0, "## SAPAAN\n- Sapaan pembuka sudah diucapkan — jangan diulang.")
        else:
            parts.insert(0, f'## SAPAAN\n- Sapa penelepon di awal dengan: "{greeting.strip()}"')
    elif mode == "s2s":
        parts.insert(0, "## SAPAAN\n- Sapaan pembuka sudah diucapkan — jangan diulang.")

    wf = workflow_config if isinstance(workflow_config, dict) else None
    if wf is None:
        embedded = cfg.get("workflow_config")
        if isinstance(embedded, dict):
            wf = embedded
    # D-19 §4.2: satu sumber. Tenant beralur memakai Alur agen saja; bentuk lama
    # (intent/fallback/penutup) hanya untuk tenant yang belum beralur.
    if not tenant_has_flow(cfg):
        parts.extend(_render_workflow_sections(wf))

    # REVAMP-FLOW-20261117 (D-19): section Alur agen dari alur terbit. Satu renderer
    # backend dipakai juga oleh endpoint pratinjau; tenant tanpa alur tidak menambah
    # section apa pun, jadi keluaran untuk konfigurasi lama tetap byte-identik.
    parts.extend(_render_flow_sections(cfg, wf, vertical=vertical, agent_name=agent_name,
                                   tenant_name=tenant_name))

    # HUM-05: SATU titik substitusi token di jalur builder tenant (pola sama
    # dengan sections.build_system_prompt): teks admin/profil — TUJUAN_PANGGILAN,
    # contoh dialog, persona — tidak boleh menyisakan `{agent_name}`,
    # `{business_name}`, atau `{location}` mentah di prompt.
    prompt = apply_agent_name("\n\n".join(parts), agent_name)
    return prompt.replace("{business_name}", business_name).replace("{location}", location)
