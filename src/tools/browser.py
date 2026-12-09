"""Caller-screen tools: site navigation and the on-screen demo widgets.

These are the ``EXTERNAL_TOOLS`` — they change what the caller sees in the
browser tab, never the database. The URL allowlist is mirrored verbatim in
``web/hooks/use-call-session.ts`` and ``web/hooks/use-sse.ts`` (see
``tests/test_navigate_allowlist_sync.py``); change all three together.
"""
from __future__ import annotations

import re
import urllib.parse


# DEMO-FIX-404: slug use-case yang benar-benar ada di situs marketing
# (web/lib/i18n/dictionaries/id.ts useCase.pages). Regex lama menerima slug
# apa pun → agent bisa mengarang /use-case/scafe → user melihat 404.
VALID_USE_CASE_SLUGS = {"hospitality", "restoran", "klinik", "retail", "properti", "logistik"}
# Sinonim umum yang diucapkan/diketik user → slug kanonik (lowercase).
_USE_CASE_SLUG_SYNONYMS = {
    "scafe": "restoran", "cafe": "restoran", "kafe": "restoran", "resto": "restoran",
    "restaurant": "restoran", "warung": "restoran",
    "hotel": "hospitality", "villa": "hospitality", "homestay": "hospitality",
    "hospitalities": "hospitality",
    "spa": "klinik", "clinic": "klinik",
    "toko": "retail", "store": "retail", "toko-online": "retail",
    "property": "properti", "sewa": "properti",
    "kurir": "logistik", "pengiriman": "logistik", "logistic": "logistik",
}


def _canonical_use_case_slug(slug: str) -> str | None:
    """Slug tak dikenal → slug kanonik via sinonim; None bila tetap tak dikenal."""
    s = (slug or "").strip().lower()
    if s in VALID_USE_CASE_SLUGS:
        return s
    return _USE_CASE_SLUG_SYNONYMS.get(s)


# NAV-01: SEMUA halaman publik marketing boleh jadi tujuan navigate_browser.
# Teks regex ini MIRRORED VERBATIM di web/hooks/use-call-session.ts dan
# web/hooks/use-sse.ts — tests/test_navigate_allowlist_sync.py membandingkan
# ketiganya secara literal; jangan ubah satu tempat saja.
# Navigation stays on real product/doc pages. Pricing, plan comparison and
# signup targets are intentionally absent: the voice agent does not tour or
# open commercial pages on the caller's behalf.
_NAVIGATE_PATH_ALLOW = re.compile(r"^\/(?:$|booking\/?|language\/?|use-case\/?|use-case\/[\w-]+\/?|support\/?|security\/?|privacy\/?|terms\/?|refund\/?)$")
_NAVIGATE_FRAG_ALLOW = re.compile(r"^(?:demo|faq|cara-kerja|keamanan|fitur|kalkulator|industri)$")
_NAVIGATE_BLOCK = re.compile(r"^\/(?:api|tickets|knowledge|ops|dashboard|onboarding)(?:\/|$)")

# DEMO-V2: tujuan tertutup untuk agen demo — model memilih enum, server memetakan
# ke path#fragmen (tidak ada URL karangan). Fragmen = id elemen di halaman yang
# di-scroll + disorot klien; daftar-* membuka pendaftaran (wajib izin, lihat prompt).
NAVIGATE_TARGETS: dict[str, str] = {
    "beranda": "/",
    "fitur": "/#fitur",
    "kalkulator": "/#kalkulator",
    "cara-kerja": "/#cara-kerja",
    "industri": "/#industri",
    "keamanan": "/#keamanan",
    "faq": "/#faq",
    "booking": "/booking",
    "bahasa": "/language",
    "use-case": "/use-case",
    **{f"use-case-{slug}": f"/use-case/{slug}" for slug in sorted(VALID_USE_CASE_SLUGS)},
    "bantuan": "/support",
    "keamanan-detail": "/security",
    "privasi": "/privacy",
    "syarat": "/terms",
    "refund": "/refund",
}


def _normalize_navigate_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return s
    # DEMO-FIX-404: sinonim slug use-case → slug kanonik sejak awal.
    m = re.match(r"^/?(?:use-case|usecase|use_case)/([\w-]+)/?$", s.strip().lower())
    if m:
        canon = _canonical_use_case_slug(m.group(1))
        if canon is not None:
            return f"/use-case/{canon}"
    if not s.startswith("/"):
        s = "/" + s.lstrip("/")
    parsed = urllib.parse.urlparse(s)
    path = parsed.path.lower()
    frag = parsed.fragment.lower() if parsed.fragment else ""
    s = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, parsed.params, parsed.query, frag))
    return s


def _denied(message: str = "url not allowed") -> dict:
    return {"ok": False, "error": message}


def _apply_target(payload: dict) -> dict | None:
    """Map the enum target to its path and normalise an explicit url, in place."""
    target = payload.get("target")
    if isinstance(target, str) and target.strip():
        mapped = NAVIGATE_TARGETS.get(target.strip().lower())
        if mapped is None:
            return _denied("target not allowed")
        payload["url"] = mapped
    if isinstance(payload.get("url"), str):
        payload["url"] = _normalize_navigate_url(payload["url"])
    return None


def _url_is_forbidden(url: str) -> bool:
    """Absolute, external or scheme-bearing urls are never navigated to."""
    if "://" in url or url.startswith("//"):
        return True
    if "javascript:" in url.lower():
        return True
    parsed = urllib.parse.urlparse(url)
    return bool(parsed.scheme or parsed.netloc)


def _path_is_forbidden(decoded_path: str) -> bool:
    """Traversal, app routes and paths outside the marketing allowlist."""
    if ".." in decoded_path.split("/"):
        return True
    if _NAVIGATE_BLOCK.match(decoded_path):
        return True
    return not _NAVIGATE_PATH_ALLOW.match(decoded_path)


def _canonical_use_case_path(decoded_path: str) -> tuple[bool, str | None]:
    """DEMO-FIX-404: (allowed, canonical) for a ``/use-case/<slug>`` path.

    A slug unknown even after synonyms is rejected (it used to pass and become a
    404 on the site); a known slug is rewritten to its canonical path. Any other
    path is ``(True, None)``.
    """
    m = re.match(r"^/use-case/([\w-]+)/?$", decoded_path)
    if not m:
        return True, None
    canon = _canonical_use_case_slug(m.group(1))
    if canon is None:
        return False, None
    return True, f"/use-case/{canon}" if canon != m.group(1) else None


def _fragment_allowed(fragment: str) -> bool:
    """A fragment must be absent or one of the known in-page sections."""
    return not fragment or bool(_NAVIGATE_FRAG_ALLOW.match(fragment))


def navigate_browser(payload: dict) -> dict:
    target_error = _apply_target(payload)
    if target_error is not None:
        return target_error
    url = (payload.get("url") or "").strip()
    if not url:
        return _denied()
    if _url_is_forbidden(url):
        return _denied()
    parsed = urllib.parse.urlparse(url)
    decoded_path = urllib.parse.unquote(parsed.path or "/")
    if _path_is_forbidden(decoded_path):
        return _denied()
    allowed, canonical_path = _canonical_use_case_path(decoded_path)
    if not allowed:
        return _denied()
    if canonical_path is not None:
        payload["url"] = canonical_path
        url = canonical_path
    if not _fragment_allowed(parsed.fragment):
        return _denied()
    return {"ok": True, "url": url}


# DEMO-V2: loss calculator = landing-page formula (web/app/(marketing)/page.tsx
# LossCalculator): lost = orders/week × value × 4. The ranges and the step match
# the slider so the spoken numbers equal the numbers on screen.
CALC_ORDERS_RANGE = (1, 30)
CALC_VALUE_RANGE = (100_000, 5_000_000)
CALC_VALUE_STEP = 50_000


def fill_calculator(payload: dict) -> dict:
    from src.prompts.tts import _int_to_words

    try:
        orders = int(round(float(payload.get("orders_per_week"))))
        value = int(round(float(payload.get("order_value"))))
    except (TypeError, ValueError):
        return {"ok": False, "error": "numbers are unclear: ask for missed orders per week and the value of one order"}
    if not (CALC_ORDERS_RANGE[0] <= orders <= CALC_ORDERS_RANGE[1]):
        return {"ok": False, "error": (
            "missed orders per week must be between 1 and 30; explain the range politely "
            "and ask for a number inside it, never say 'outside the calculator range'"
        )}
    value = int(round(value / CALC_VALUE_STEP)) * CALC_VALUE_STEP
    if not (CALC_VALUE_RANGE[0] <= value <= CALC_VALUE_RANGE[1]):
        return {"ok": False, "error": (
            "the value of one order must be between Rp100,000 and Rp5,000,000; explain the range politely "
            "and ask for a number inside it, never say 'outside the calculator range'"
        )}
    lost = orders * value * 4
    words = lambda n: _int_to_words(n) + " rupiah"  # noqa: E731
    instruksi = (
        f"The caller's calculator on screen is filled. Say the estimated loss: about {words(lost)} per month. "
        "Do not claim savings or compare it with a price; answer follow-up questions from the knowledge base and "
        "offer the relevant next step."
    )
    return {"ok": True, "orders_per_week": orders, "order_value": value, "lost": lost,
            "instruksi": instruksi}


# LANDING-V3-T2: hanya demo publik. Roleplay (agen = resepsionis bisnis penelepon)
# menghasilkan contoh ringkasan yang tampil di layar pengunjung lewat event
# tool_result; TIDAK menulis tiket, tidak menyimpan apa pun. Teks dipotong dan
# angka jumlah orang dijepit supaya kartu di layar tetap wajar.
_PREVIEW_TEXT_FIELDS = {"business_name": 60, "request": 60, "customer_name": 40, "when": 60, "notes": 120}


def preview_ticket(payload: dict) -> dict:
    slots: dict = {}
    for key, cap in _PREVIEW_TEXT_FIELDS.items():
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            slots[key] = " ".join(val.split())[:cap]
    if "request" not in slots:
        return {"ok": False, "error": "jenis permintaan belum jelas: tanyakan dulu apa yang ingin dipesan"}
    try:
        pax = int(payload.get("party_size")) if payload.get("party_size") not in (None, "") else None
    except (TypeError, ValueError):
        pax = None
    if pax is not None and 1 <= pax <= 500:
        slots["party_size"] = pax
    return {"ok": True, "slots": slots,
            "instruksi": ("Ringkasan sudah tampil di layar penelepon sebagai contoh yang masuk ke dashboard timnya. "
                          "Tutup roleplay: katakan tim bisnis yang mengonfirmasi, jangan mengonfirmasi ketersediaan, "
                          "lalu kembali sebagai resepsionis Voice Now dan simpulkan manfaatnya dalam satu kalimat.")}
