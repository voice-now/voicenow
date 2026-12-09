"""Load structured YAML knowledge + render sections to prompt text.

B2B-07: schema vertikal-netral — `identity / offerings / policies /faq`.
Satu offering wajib {id, name}; field opsional {pax, price, pool, desc}
disisipkan ke teks hanya bila ada, jadi villa, restoran, atau klinik
semuanya lewat schema yang sama tanpa key kamar-spesifik.
"""

from __future__ import annotations

import contextlib
import os
from contextvars import ContextVar
from pathlib import Path

import yaml

# P0-1: path KB demo eksplisit. DEFAULT_PATH = fallback relatif demo-only
# (container tetap baca /app/data/knowledge.yaml); override via env
# DEMO_KNOWLEDGE_PATH untuk test/isolasi. Jangan absolutkan fallback.
DEFAULT_PATH = Path("data/knowledge.yaml")


def default_path() -> Path:
    """Path KB demo efektif: swap eksplisit > env > fallback relatif.

    Swap langsung DEFAULT_PATH (preview/test) menang bila nilainya sudah
    bukan fallback bawaan; bila tak di-swap, env DEMO_KNOWLEDGE_PATH menang.
    """
    if DEFAULT_PATH != Path("data/knowledge.yaml"):
        return DEFAULT_PATH
    _env = os.environ.get("DEMO_KNOWLEDGE_PATH")
    if _env:
        return Path(_env)
    return DEFAULT_PATH


# UI-A10: cakupan draft request-local untuk preview admin. ContextVar —
# tiap request/thread/async-task melihat nilainya sendiri, jadi dua preview
# paralel tidak bisa saling membaca draft, dan panggilan live (tanpa scope)
# selalu membaca path live. Preview endpoint memakai `draft_scope(data)`.
_draft_data: ContextVar[dict | None] = ContextVar("kb_draft_data", default=None)


@contextlib.contextmanager
def draft_scope(data: dict):
    """Aktifkan `data` (hasil validasi YAML draft) sebagai sumber KB untuk
    blok ini saja. Bersarang aman; reset mengembalikan nilai sebelumnya."""
    token = _draft_data.set(data)
    try:
        yield data
    finally:
        _draft_data.reset(token)


def draft_data() -> dict | None:
    """Data draft aktif untuk konteks ini, atau None (jalur live)."""
    return _draft_data.get()

REQUIRED_TOP_KEYS = {"identity", "offerings", "policies", "faq"}
REQUIRED_IDENTITY_KEYS = {"name"}
REQUIRED_OFFERING_KEYS = {"id", "name"}
# checkin/checkout/cancellation_days opsional: KB tenant hanya memuat kebijakan yang
# memang diberikan tenant (seed placeholder vertikal dibuang 2026-09-22).
REQUIRED_POLICY_KEYS: set[str] = set()
REQUIRED_FAQ_KEYS = {"q", "a"}

# DEMO-KB-LEGAL (2026-09-29): section legal & payment opsional — file lama tanpa
# keduanya tetap sah; bila ada, strukturnya divalidasi (legal.terms/privacy/refund
# = list string TTS-ready; payment = mapping string).
LEGAL_SUBKEYS = ("terms", "privacy", "refund")
PAYMENT_SUBKEYS = ("methods", "billing_cycle", "topup", "refund_ref", "source_page")

# NAT-02/NAT-06: optional identity extensions — validated if present, not required.
VALID_LANGUAGES = {"id", "en", "auto"}
VALID_VERBOSITIES = {"ringkas", "seimbang", "hangat"}


def _validate(data: dict) -> None:
    # PR-2 review I1: YAML valid-secara-sintaks tapi bukan mapping (list/scalar)
    # atau item bukan dict harus ValueError — bukan AttributeError yang lolos
    # jadi HTTP 500 di PUT/preview.
    if not isinstance(data, dict):
        raise ValueError(f"knowledge.yaml: root must be a mapping, got {type(data).__name__}")
    missing = REQUIRED_TOP_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"knowledge.yaml: missing top-level keys: {sorted(missing)}")
    identity = data.get("identity")
    if not isinstance(identity, dict):
        raise ValueError(f"knowledge.yaml: identity must be a mapping, got {type(identity).__name__}")
    id_missing = REQUIRED_IDENTITY_KEYS - set(identity.keys())
    if id_missing:
        raise ValueError(f"knowledge.yaml: identity missing keys: {sorted(id_missing)}")
    # NAT-02/NAT-06: optional identity.language — if present, must be id/en/auto
    lang = identity.get("language")
    if lang is not None and lang not in VALID_LANGUAGES:
        raise ValueError(f"knowledge.yaml: identity.language must be one of {sorted(VALID_LANGUAGES)}, got {lang!r}")
    verbosity = identity.get("verbosity")
    if verbosity is not None and verbosity not in VALID_VERBOSITIES:
        raise ValueError(f"knowledge.yaml: identity.verbosity must be one of {sorted(VALID_VERBOSITIES)}, got {verbosity!r}")
    # agent_name optional — if present, must be non-empty string
    an = identity.get("agent_name")
    if an is not None and not isinstance(an, str):
        raise ValueError(f"knowledge.yaml: identity.agent_name must be string, got {type(an).__name__}")
    # NAT-06: optional exemplars — per-tenant dialog examples (id/en strings)
    exemplars = data.get("exemplars")
    if exemplars is not None:
        if not isinstance(exemplars, dict):
            raise ValueError(f"knowledge.yaml: exemplars must be mapping, got {type(exemplars).__name__}")
        for k in ("id", "en"):
            if k in exemplars and not isinstance(exemplars[k], str):
                raise ValueError(f"knowledge.yaml: exemplars.{k} must be string")
    for i, offering in enumerate(data.get("offerings") or []):
        if not isinstance(offering, dict):
            raise ValueError(f"knowledge.yaml: offerings[{i}] must be a mapping")
        m = REQUIRED_OFFERING_KEYS - set(offering.keys())
        if m:
            raise ValueError(f"knowledge.yaml: offerings[{i}] missing keys: {sorted(m)}")
    policies = data.get("policies")
    if not isinstance(policies, dict):
        raise ValueError(f"knowledge.yaml: policies must be a mapping, got {type(policies).__name__}")
    pol_missing = REQUIRED_POLICY_KEYS - set(policies.keys())
    if pol_missing:
        raise ValueError(f"knowledge.yaml: policies missing keys: {sorted(pol_missing)}")
    for i, item in enumerate(data.get("faq") or []):
        if not isinstance(item, dict):
            raise ValueError(f"knowledge.yaml: faq[{i}] must be a mapping")
        m = REQUIRED_FAQ_KEYS - set(item.keys())
        if m:
            raise ValueError(f"knowledge.yaml: faq[{i}] missing keys: {sorted(m)}")
    legal = data.get("legal")
    if legal is not None:
        if not isinstance(legal, dict):
            raise ValueError(f"knowledge.yaml: legal must be a mapping, got {type(legal).__name__}")
        for sub in LEGAL_SUBKEYS:
            if sub in legal:
                items = legal[sub]
                if not isinstance(items, list) or not all(isinstance(x, str) and x.strip() for x in items):
                    raise ValueError(f"knowledge.yaml: legal.{sub} must be a list of non-empty strings")
    payment = data.get("payment")
    if payment is not None:
        if not isinstance(payment, dict):
            raise ValueError(f"knowledge.yaml: payment must be a mapping, got {type(payment).__name__}")
        for k, v in payment.items():
            if not isinstance(v, str):
                raise ValueError(f"knowledge.yaml: payment.{k} must be a string, got {type(v).__name__}")


def empty_kb() -> dict:
    """Valid, empty knowledge block for installs that have no demo KB yet.

    A self-hosted deploy starts without `data/knowledge.yaml`; rendering an
    empty block keeps the prompt free of error markers instead of leaking
    ``(section gagal dirender)`` to the agent.
    """
    return {"identity": {}, "offerings": [], "policies": {}, "faq": []}


_EMPTY_KB_WARNED = False


def load_yaml(path: Path | str | None = None) -> dict:
    """Load + validate knowledge YAML. Raises ValueError on schema violation.

    `path=None` → default_path() dibaca saat call (bukan saat def), jadi test
    bisa monkeypatch DEFAULT_PATH dan dua build_system_prompt() berurutan
    melihat isi file yang berbeda tanpa re-import.

    UI-A10: bila `path` None dan `draft_scope` aktif di konteks ini, data
    draft dipakai langsung (sudah tervalidasi) — tanpa menyentuh disk/global.

    Missing file: an *explicit* path (argument, `DEMO_KNOWLEDGE_PATH`, or a
    swapped `DEFAULT_PATH`) still raises FileNotFoundError, because the
    operator asked for that file. The bare default path missing is the normal
    self-hosted start — it degrades to `empty_kb()`.
    """
    if path is None:
        draft = _draft_data.get()
        if draft is not None:
            return draft
    explicit = path is not None or DEFAULT_PATH != Path("data/knowledge.yaml")
    env_path = os.environ.get("DEMO_KNOWLEDGE_PATH")
    p = Path(path) if path is not None else default_path()
    if not p.exists():
        if explicit or env_path:
            raise FileNotFoundError(
                f"knowledge file not found: {p} "
                "(set DEMO_KNOWLEDGE_PATH ke file YAML KB yang valid)"
            )
        global _EMPTY_KB_WARNED
        if not _EMPTY_KB_WARNED:
            import sys as _sys

            print(
                f"[prompts] knowledge file not found: {p} — rendering an empty "
                "knowledge block (set DEMO_KNOWLEDGE_PATH to use a KB)",
                file=_sys.stderr,
            )
            _EMPTY_KB_WARNED = True
        return empty_kb()
    with p.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    _validate(data)
    return data


def identity(data: dict | None = None) -> dict:
    """identity block dari KB; {} kalau tidak ada (pemanggil pakai fallback)."""
    return (data if data is not None else load_yaml()).get("identity") or {}


def _rupiah_short(n: int) -> str:
    """Compact 'Rp 1.500.000' string for prompt context. Full spoken form via tts.rupiah_to_words."""
    return f"Rp {n:,}".replace(",", ".")


def _render_offerings(items: list[dict], default_unit: str = "malam") -> str:
    """Renderer generik: sisipkan field opsional hanya bila ada.

    Urutan: name, pax, price, pool, desc. Data villa lengkap merender
    identik dengan renderer kamar lama.
    """
    lines = []
    for o in items:
        bits = [o["name"]]
        if o.get("pax") is not None:
            bits.append(f"{o['pax']} orang")
        if o.get("price") is not None:
            unit = o.get("unit") or default_unit
            bits.append(_rupiah_short(o["price"]) + (f"/{unit}" if unit else ""))
        if o.get("pool"):
            bits.append("kolam pribadi" if o["pool"] == "private" else "kolam bersama")
        if o.get("desc"):
            bits.append(str(o["desc"]))
        # name dipisah ':', field berikutnya ', ' — sama dengan render kamar lama.
        lines.append(f"- {bits[0]}: " + ", ".join(bits[1:]))
    return "\n".join(lines)  # HUM-04: kosong → "", bagian di-skip builder (tanpa placeholder)


def _render_policies(p: dict) -> str:
    bits = []
    if p.get("business_hours"):
        bits.append(f"Jam operasional: {p['business_hours']}")
    if p.get("checkin") and p.get("checkout"):
        bits.append(f"Check-in {p['checkin']}, check-out {p['checkout']}")
    if p.get("cancellation_days") is not None:
        bits.append(f"Batal gratis sampai {p['cancellation_days']} hari sebelum menginap")
    if p.get("breakfast_included"):
        bits.append("Sarapan termasuk")
    if p.get("airport_transfer_idr"):
        bits.append(f"Antar-jemput bandara {_rupiah_short(p['airport_transfer_idr'])}")
    return ". ".join(bits) + "." if bits else ""  # HUM-04: kosong → "" (tanpa placeholder)


def _render_faq(items: list[dict]) -> str:
    if not items:
        return ""  # HUM-04: kosong → "" (tanpa placeholder)
    lines = []
    for item in items:
        lines.append(f'Q: {item["q"]}\nA: {item["a"]}')
    return "\n".join(lines)


def _render_legal(legal: dict) -> str:
    """Render section LEGAL: kebijakan terms/privacy/refund siap-ucap.

    Setiap blok selalu diakhugi rujukan halaman sumber agar agen menyebut
    halaman resminya (kriteria funnel: jawaban → halaman).
    """
    if not legal:
        return ""  # HUM-04: kosong → "" (tanpa placeholder)
    titles = {"terms": "SYARAT & KETENTUAN", "privacy": "PRIVASI", "refund": "PENGEMBALIAN DANA (REFUND)"}
    out = []
    for sub in LEGAL_SUBKEYS:
        items = legal.get(sub) or []
        if not items:
            continue
        out.append(f"{titles[sub]}:")
        out.extend(f"- {x}" for x in items)
        out.append("")
    return "\n".join(out).strip()


def _render_payment(payment: dict) -> str:
    """Render section PEMBAYARAN: metode, siklus, top-up, rujukan refund."""
    if not payment:
        return ""  # HUM-04: kosong → "" (tanpa placeholder)
    lines = ["PEMBAYARAN:"]
    if payment.get("methods"):
        lines.append(f"- Metode: {payment['methods']}")
    if payment.get("billing_cycle"):
        lines.append(f"- Siklus: {payment['billing_cycle']}")
    if payment.get("topup"):
        lines.append(f"- Top-up: {payment['topup']}")
    if payment.get("refund_ref"):
        lines.append(f"- Refund: {payment['refund_ref']}")
    if payment.get("source_page"):
        lines.append(f"- Rujukan: {payment['source_page']}")
    return "\n".join(lines)


def render_section(name: str, data: dict | None = None, *, chat_vertical: str | None = None) -> str:
    """Render a knowledge section by name. `data` defaults to load_yaml() result."""
    data = data if data is not None else load_yaml()
    if name == "offerings":
        return _render_offerings(data["offerings"], "malam" if chat_vertical in (None, "villa") else "")
    if name == "policies":
        policies = data["policies"]
        body = _render_policies(policies)
        if chat_vertical is None:
            return body
        ident = data["identity"]
        details = (("Alamat", _first_text(ident.get("address"), ident.get("location"))),
                   ("Parkir", _first_text(policies.get("parking"), policies.get("parkir"), ident.get("parking"))),
                   ("Layanan", _first_text(policies.get("services"))))
        return "\n".join(line for line in [body, *(f"{label}: {value}" for label, value in details if value)] if line)
    if name == "faq":
        return _render_faq(data["faq"])
    if name == "legal":
        return _render_legal(data.get("legal") or {})
    if name == "payment":
        return _render_payment(data.get("payment") or {})
    raise ValueError(f"unknown knowledge section: {name}")


# HUM-06 (§6.4): INFO INTI — fakta yang boleh dijawab LANGSUNG tanpa tool di
# varian prompt S2S. Diambil dari identity/policies/payment/offerings KB tenant;
# key yang tidak ada di KB dilewati (tanpa placeholder, §5.1).
_INFO_INTI_KONTAK_KEYS = ("phone", "whatsapp", "contact", "email")
_INFO_INTI_OFFERING_MAX = 5
# Handset UAT 20 Okt: 60 memotong "…; harga 87 ribu" — harga hilang dari prompt.
_INFO_INTI_NAME_MAX = 120

# INFO INTI row labels. English is the default; the Indonesian labels the agents
# were tuned with stay behind locale="id".
_INFO_INTI_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "address": "Address",
        "hours": "Opening hours",
        "open_now": "Open now",
        "closed_now": "Closed now",
        "parking": "Parking",
        "contact": "Contact",
        "payment": "Payment",
        "facilities": "Facilities",
        "breakfast_yes": "breakfast included",
        "breakfast_no": "breakfast not included",
        "checkin": "check-in",
        "checkout": "check-out",
        "transfer": "airport transfer",
        "menu": "Main menu/services",
        "services": "Main services",
    },
    "id": {
        "address": "Alamat",
        "hours": "Jam buka",
        "open_now": "Saat ini: buka",
        "closed_now": "Saat ini: tutup",
        "parking": "Parkir",
        "contact": "Kontak",
        "payment": "Pembayaran",
        "facilities": "Fasilitas",
        "breakfast_yes": "sarapan termasuk",
        "breakfast_no": "sarapan tidak termasuk",
        "checkin": "check-in",
        "checkout": "check-out",
        "transfer": "transfer bandara",
        "menu": "Menu/layanan andalan",
        "services": "Layanan andalan",
    },
}


def _first_text(*values) -> str:
    for v in values:
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _clip_words(text: str, limit: int) -> str:
    """Potong di batas kata (info andalan tidak berhenti di tengah kata)."""
    t = text.strip()
    if len(t) <= limit:
        return t
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(",;.")
    return (cut or t[:limit]).strip()


def render_info_inti(data: dict | None = None, locale: str | None = None) -> str:
    """Blok INFO INTI varian S2S: alamat, jam buka, parkir, kontak/pembayaran,
    fakta kebijakan ringkas (sarapan/check-in-out/transfer — HUM-08R), lalu
    3–5 menu/layanan andalan + harga bila tersedia.

    Kosong → "" (builder men-skip section — §5.1 tanpa placeholder).

    English-first: ``locale`` defaults to the KB ``identity.language`` (the value
    ``kb_render.render_knowledge_yaml`` writes from the tenant's configured
    language), then to ``en``. The tuned Indonesian labels stay behind
    ``locale="id"``. The ``INFO INTI:`` heading itself stays for both locales: it
    is the section marker that matches ``## INFO_INTI``.
    """
    data = data if data is not None else load_yaml()
    ident = data.get("identity") or {}
    pol = data.get("policies") or {}
    from src.prompts.locales import normalize_locale

    raw_locale = locale if locale is not None else (
        ident.get("language") if isinstance(ident, dict) else None
    )
    loc = normalize_locale(raw_locale)
    labels = _INFO_INTI_LABELS[loc]
    lines: list[str] = []
    alamat = _first_text(ident.get("address"), ident.get("location"))
    if alamat:
        lines.append(f"- {labels['address']}: {alamat}")
    hours = _first_text(pol.get("business_hours"), ident.get("business_hours"))
    if hours:
        from src.prompts.hours import closed_days_note, evaluate_now
        from src.prompts.tts import hours_to_speech

        note = closed_days_note(hours, loc)
        # WA-TIME: digit "10.00 – 22.00" dibaca Omni "sepuluh nol" — render
        # kata alami + status saat ini (WA 3 Nov 01.18 WITA dijawab "buka").
        # English keeps the digits (the English prompt renders clocks as digits too).
        spoken_hours = hours_to_speech(hours) if loc == "id" else hours
        line = f"- {labels['hours']}: {spoken_hours}" + (f" ({note})" if note else "")
        status = evaluate_now(hours)
        if status == "open":
            line += f". {labels['open_now']}"
        elif status == "closed":
            line += f". {labels['closed_now']}"
        lines.append(line)
    parkir = _first_text(pol.get("parking"), pol.get("parkir"), ident.get("parking"))
    if parkir:
        lines.append(f"- {labels['parking']}: {parkir}")
    kontak = _first_text(*(ident.get(k) for k in _INFO_INTI_KONTAK_KEYS), pol.get("contact"))
    if kontak:
        lines.append(f"- {labels['contact']}: {kontak}")
    payment = data.get("payment") or {}
    bayar = _first_text(payment.get("methods"), pol.get("payment"))
    if bayar:
        lines.append(f"- {labels['payment']}: {bayar}")
    # HUM-08R (§8 putaran 2): fakta kebijakan ringkas ikut INFO INTI supaya
    # dijawab LANGSUNG tanpa tool — pertanyaan "sarapan termasuk?" (villa_02,
    # bahasa Inggris) tidak boleh memicu search_business_info. Key yang tidak
    # ada di KB dilewati (tanpa placeholder).
    fasilitas: list[str] = []
    if "breakfast_included" in pol:
        fasilitas.append(labels["breakfast_yes"] if pol.get("breakfast_included")
                         else labels["breakfast_no"])
    _ci = _first_text(pol.get("checkin"), pol.get("check_in"))
    _co = _first_text(pol.get("checkout"), pol.get("check_out"))
    if _ci:
        fasilitas.append(f"{labels['checkin']} {_ci}")
    if _co:
        fasilitas.append(f"{labels['checkout']} {_co}")
    if pol.get("airport_transfer_idr") is not None:
        fasilitas.append(f"{labels['transfer']} {_rupiah_short(pol['airport_transfer_idr'])}")
    if fasilitas:
        lines.append(f"- {labels['facilities']}: " + ", ".join(fasilitas))
    items: list[str] = []
    for o in (data.get("offerings") or [])[:_INFO_INTI_OFFERING_MAX]:
        if not isinstance(o, dict) or not str(o.get("name") or "").strip():
            continue
        label = _clip_words(str(o["name"]), _INFO_INTI_NAME_MAX)
        if o.get("price") is not None:
            label += f" ({_rupiah_short(o['price'])})"
        items.append(label)
    if items:
        lines.append(f"- {labels['menu']}: " + "; ".join(items))
    elif _first_text(pol.get("services")):
        lines.append(f"- {labels['services']}: " + _first_text(pol.get("services")))
    if not lines:
        return ""
    from src.prompts.tts import spell_rupiah

    # Handset 20 Okt: nominal ditulis dalam kata supaya Omni mengucapkannya
    # dalam bahasa Indonesia, bukan "Rp45.000" dibaca Inggris/digit. English
    # keeps "Rp 45.000": digits are the right reading there.
    text = "INFO INTI:\n" + "\n".join(lines)
    return spell_rupiah(text) if loc == "id" else text


if __name__ == "__main__":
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
